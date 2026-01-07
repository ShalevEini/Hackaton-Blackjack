import socket
import struct
import sys
from protocol import *

# ANSI Colors for fun output
MAGENTA = "\033[95m"
YELLOW = "\033[93m"
RESET = "\033[0m"
RED = "\033[91m"
BJ = "\033[1;96m"   # Bold Cyan for "BLACKJACK!"
GREEN = "\033[92m"
CYAN = "\033[96m"




SUITS = ["♥", "♦", "♣", "♠"] 
RANKS = ["?", "A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]

class BlackijeckyClient:
    def __init__(self):
        self.team_name = "Team_Bros" 
        
    def start(self):
        print("Client started, listening for offer requests...")

        # 1. Listen for UDP Offer
        udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

        udp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            udp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)

        udp_socket.bind(('', UDP_PORT))

        while True:
            try:
                data, addr = udp_socket.recvfrom(1024)
                offer = Packet.unpack_offer(data)

                if offer:
                    server_tcp_port, server_name = offer
                    print(f"Received offer from {addr[0]}:{server_tcp_port} ({server_name})")
                    self.connect_and_play(addr[0], server_tcp_port, server_name)
                    print("Client started, listening for offer requests...")

            except KeyboardInterrupt:
                print("\nClient shutting down.")
                return
            except Exception as e:
                print(f"Error in listener loop: {e}")





    def connect_and_play(self, server_ip, server_port, server_name):
        tcp_sock = None
        balance_cents = 10000  # $100.00 each new session

        supports_split = ("SPLIT" in server_name.upper())

        def fmt_money(cents: int) -> str:
            return f"${cents/100:.2f}"

        try:
            print(f"Connected to '{server_ip}:{server_port}'.")
            print()

            # Ask rounds
            while True:
                try:
                    user_input = input("How many rounds to play? (1-255): ").strip()
                    rounds = int(user_input)
                    if 1 <= rounds <= 255:
                        break
                    print("Please enter a number between 1-255.")
                except ValueError:
                    print("Please enter a number between 1-255.")
                except KeyboardInterrupt:
                    print("\nStopped by user. Returning to listening mode.\n")
                    return

            # TCP connect
            tcp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            tcp_sock.connect((server_ip, server_port))
            tcp_sock.settimeout(5.0)

            # Send request
            req_pkt = Packet.pack_request(rounds, self.team_name)
            tcp_sock.sendall(req_pkt)

            wins = 0
            rounds_played = 0

            for i in range(rounds):
                if balance_cents <= 0:
                    print(f"{YELLOW}You are out of money. Ending session.{RESET}")
                    break

                # Bet input
                while True:
                    try:
                        print(f"{GREEN}Current balance: {fmt_money(balance_cents)}{RESET}")
                        bet_input = input("Place your bet for this round (whole dollars): $").strip()
                        bet_dollars = int(bet_input)

                        max_bet_dollars = balance_cents // 100
                        if 1 <= bet_dollars <= max_bet_dollars:
                            bet_cents = bet_dollars * 100
                            break

                        print(f"Please enter a whole number between 1 and {max_bet_dollars}.")
                    except ValueError:
                        print("Please enter a whole number (e.g., 5).")
                    except KeyboardInterrupt:
                        print("\nStopped by user. Returning to listening mode.\n")
                        return

                print(f"\n--- Round {i+1} ---")

                delta_cents, round_outcome = self.play_round(
                    tcp_sock,
                    bet_cents,
                    balance_cents,
                    supports_split
                )

                rounds_played += 1
                balance_cents += delta_cents

                if round_outcome == "win":
                    wins += 1

                print(f"{GREEN}Balance after round {i+1}: {fmt_money(balance_cents)}{RESET}")

            win_rate = (wins / rounds_played) if rounds_played > 0 else 0.0
            print(f"{MAGENTA}Finished playing {rounds_played}/{rounds} rounds, win rate: {win_rate:.2f}{RESET}")

        except KeyboardInterrupt:
            print("\nStopped by user. Returning to listening mode.\n")
        except Exception as e:
            print(f"Connection error: {e}")
        finally:
            try:
                if tcp_sock:
                    tcp_sock.close()
            except:
                pass










    # Helper to handle TCP stream fragmentation
    def recv_all(self, sock, n):
        data = b''
        while len(data) < n:
            try:
                packet = sock.recv(n - len(data))
            except socket.timeout:
                return None
            if not packet:
                return None
            data += packet
        return data


    def play_round(self, sock, bet_cents: int, balance_cents: int, supports_split: bool):
        # Returns: (delta_cents, round_outcome_str)

        def card_value(rank):
            # Ace is always 11 in this game (matches your server)
            if rank == 1:
                return 11
            if rank >= 10:
                return 10
            return rank

        def decode_hand_and_suit(suit_byte):
            # suit_byte low 2 bits = suit, high bits = hand_id (only used in split mode)
            return (suit_byte >> 2), (suit_byte & 0x3)

        def format_card(rank, suit_actual):
            card = f"{RANKS[rank]}{SUITS[suit_actual]}"
            if suit_actual in (0, 1):  # ♥ ♦
                return f"{RED}{card}{RESET}"
            return card

        def announce_blackjack():
            print(f"{BJ}╔══════════════╗{RESET}")
            print(f"{BJ}║  BLACKJACK!  ║{RESET}")
            print(f"{BJ}╚══════════════╝{RESET}")

        # -------------------------
        # State (non-split)
        # -------------------------
        cards_received_count = 0
        my_turn = True
        natural_blackjack = False
        pre_cards = []
        pre_cards_str = []
        pre_sum = 0

        current_bet_cents = bet_cents
        double_pending = False

        # -------------------------
        # State (split)
        # -------------------------
        split_mode = False
        hands = []    # each hand: {"cards_str":[], "sum":int, "bet":int, "doubled":bool, "double_pending":bool, "done":bool}
        active_hand = 0
        results = {}  # hand_id -> RESULT_*
        split_phase = "player"  # "player" -> "dealer" -> "results"

        # helper: conservative fallback if round breaks mid-way
        def conservative_split_fallback():
            # treat any missing hand result as LOSS
            delta = 0
            for hid in (0, 1):
                hand_bet = hands[hid]["bet"]
                r = results.get(hid, RESULT_LOSS)
                if r == RESULT_WIN:
                    delta += hand_bet
                elif r == RESULT_LOSS:
                    delta -= hand_bet
            if delta > 0:
                return (delta, "win")
            if delta < 0:
                return (delta, "loss")
            return (0, "tie")

        while True:
            data = self.recv_all(sock, 9)
            if not data:
                # timeout / disconnect
                if split_mode:
                    print(f"{YELLOW}Warning: connection/timeout while waiting for split results. Applying fallback.{RESET}")
                    return conservative_split_fallback()
                return (-current_bet_cents, "loss")

            unpacked = Packet.unpack_server_payload(data)
            if not unpacked:
                if split_mode:
                    print(f"{YELLOW}Warning: invalid packet while waiting for split results. Applying fallback.{RESET}")
                    return conservative_split_fallback()
                return (-current_bet_cents, "loss")

            result, rank, suit_byte = unpacked

            # -------------------------
            # FINAL RESULT PACKET(S)
            # -------------------------
            if rank == 0 and result != RESULT_ACTIVE:
                if not split_mode:
                    if result == RESULT_WIN:
                        print(f"{YELLOW}Result: You Won!{RESET}")
                        delta = (bet_cents * 3) // 2 if natural_blackjack else current_bet_cents
                        return (delta, "win")
                    if result == RESULT_LOSS:
                        print(f"{YELLOW}Result: You Lost!{RESET}")
                        return (-current_bet_cents, "loss")
                    print(f"{YELLOW}Result: Tie!{RESET}")
                    return (0, "tie")

                # split-mode: results must arrive twice
                split_phase = "results"
                hid, _ = decode_hand_and_suit(suit_byte)
                if hid not in (0, 1):
                    # weird result packet -> fallback
                    print(f"{YELLOW}Warning: invalid hand id in result packet. Applying fallback.{RESET}")
                    return conservative_split_fallback()

                results[hid] = result

                if result == RESULT_WIN:
                    print(f"{YELLOW}Hand {hid+1} Result: You Won!{RESET}")
                elif result == RESULT_LOSS:
                    print(f"{YELLOW}Hand {hid+1} Result: You Lost!{RESET}")
                else:
                    print(f"{YELLOW}Hand {hid+1} Result: Tie!{RESET}")

                # Only finish when we have BOTH results
                if 0 in results and 1 in results:
                    return conservative_split_fallback()

                # otherwise keep waiting for the other hand result
                continue

            # -------------------------
            # CARD PACKET
            # -------------------------
            if rank != 0:
                cards_received_count += 1

                # ============================================================
                # NON-SPLIT MODE
                # ============================================================
                if not split_mode:
                    suit_actual = suit_byte
                    card_str = format_card(rank, suit_actual)

                    if cards_received_count <= 2:
                        pre_cards.append((rank, suit_actual))
                        pre_cards_str.append(card_str)
                        pre_sum += card_value(rank)
                        print(f"You received: {card_str}")

                        if cards_received_count == 2 and pre_sum == 21:
                            natural_blackjack = True
                            announce_blackjack()
                            my_turn = False

                        continue

                    if cards_received_count == 3:
                        print(f"Your hand: {', '.join(pre_cards_str)}")
                        print(f"Dealer received: {card_str}")

                        if result == RESULT_ACTIVE and pre_sum < 21 and my_turn:
                            can_double = (len(pre_cards) == 2) and (2 * bet_cents <= balance_cents)

                            can_split = False
                            if supports_split and len(pre_cards) == 2:
                                same_rank = (pre_cards[0][0] == pre_cards[1][0])
                                enough_money = (2 * bet_cents <= balance_cents)
                                can_split = same_rank and enough_money

                            decision = self.make_decision(pre_cards_str, can_double, can_split, show_hand=False)

                            if decision == "split":
                                split_mode = True
                                split_phase = "player"
                                hands = [
                                    {"cards_str": [pre_cards_str[0]], "sum": card_value(pre_cards[0][0]), "bet": bet_cents,
                                    "doubled": False, "double_pending": False, "done": False},
                                    {"cards_str": [pre_cards_str[1]], "sum": card_value(pre_cards[1][0]), "bet": bet_cents,
                                    "doubled": False, "double_pending": False, "done": False}
                                ]
                                active_hand = 0
                                results = {}
                                print(f"{CYAN}SPLIT! Now playing two hands (bet duplicated).{RESET}")
                                sock.sendall(Packet.pack_client_payload(CMD_SPLIT))
                                continue

                            if decision == "double":
                                current_bet_cents = 2 * bet_cents
                                double_pending = True
                                my_turn = True
                                print(f"{CYAN}Doubling down! Bet is now ${current_bet_cents/100:.2f}{RESET}")
                                sock.sendall(Packet.pack_client_payload(CMD_HIT))
                                continue

                            if decision == "hit":
                                sock.sendall(Packet.pack_client_payload(CMD_HIT))
                            else:
                                my_turn = False
                                sock.sendall(Packet.pack_client_payload(CMD_STAND))

                        continue

                    if my_turn:
                        pre_cards_str.append(card_str)
                        pre_sum += card_value(rank)
                        print(f"You received: {card_str}")

                        if result != RESULT_ACTIVE:
                            my_turn = False
                            continue

                        if double_pending:
                            double_pending = False
                            my_turn = False
                            sock.sendall(Packet.pack_client_payload(CMD_STAND))
                            continue

                        if pre_sum >= 21:
                            my_turn = False
                            continue

                        if result == RESULT_ACTIVE:
                            decision = self.make_decision(pre_cards_str, can_double=False, can_split=False)
                            if decision == "hit":
                                sock.sendall(Packet.pack_client_payload(CMD_HIT))
                            else:
                                my_turn = False
                                sock.sendall(Packet.pack_client_payload(CMD_STAND))
                    else:
                        print(f"Dealer drew: {card_str}")

                    continue

                # ============================================================
                # SPLIT MODE
                # ============================================================
                hid, suit_actual = decode_hand_and_suit(suit_byte)
                card_str = format_card(rank, suit_actual)

                # If we already started receiving results, ANY card packet is protocol desync -> fallback
                if split_phase == "results":
                    print(f"{YELLOW}Warning: received card after results phase started. Applying fallback.{RESET}")
                    return conservative_split_fallback()

                # Determine if dealer phase (all hands done)
                all_done = True
                for h in hands:
                    if not h["done"]:
                        all_done = False
                        break

                if all_done:
                    split_phase = "dealer"
                    print(f"Dealer drew: {card_str}")
                    continue

                # Player phase
                if hid not in (0, 1) or hid >= len(hands):
                    # unexpected, treat as dealer card (don’t corrupt hands)
                    print(f"Dealer drew: {card_str}")
                    continue

                hands[hid]["cards_str"].append(card_str)
                hands[hid]["sum"] += card_value(rank)
                print(f"Hand {hid+1} received: {card_str}")

                # If doubled: after 1 card => auto-stand
                if hands[hid]["double_pending"]:
                    hands[hid]["double_pending"] = False
                    hands[hid]["done"] = True
                    if result == RESULT_ACTIVE and hands[hid]["sum"] < 21:
                        sock.sendall(Packet.pack_client_payload(CMD_STAND))
                    continue

                if hands[hid]["sum"] >= 21:
                    hands[hid]["done"] = True
                    continue

                # Prompt decision only for active hand
                while active_hand < len(hands) and hands[active_hand]["done"]:
                    active_hand += 1

                if hid != active_hand:
                    continue

                if result == RESULT_ACTIVE:
                    committed = sum(h["bet"] for h in hands)
                    can_double = (len(hands[hid]["cards_str"]) == 2) and (not hands[hid]["doubled"]) and (balance_cents >= committed + bet_cents)

                    decision = self.make_decision(
                        hands[hid]["cards_str"],
                        can_double=can_double,
                        can_split=False
                    )

                    if decision == "hit":
                        sock.sendall(Packet.pack_client_payload(CMD_HIT))
                    elif decision == "stand":
                        hands[hid]["done"] = True
                        sock.sendall(Packet.pack_client_payload(CMD_STAND))
                    elif decision == "double":
                        hands[hid]["doubled"] = True
                        hands[hid]["bet"] += bet_cents
                        hands[hid]["double_pending"] = True
                        print(f"{CYAN}Doubling down! Hand {hid+1} bet is now ${hands[hid]['bet']/100:.2f}{RESET}")
                        sock.sendall(Packet.pack_client_payload(CMD_HIT))
                    else:
                        hands[hid]["done"] = True
                        sock.sendall(Packet.pack_client_payload(CMD_STAND))












    def make_decision(self, cards, can_double: bool, can_split: bool, show_hand: bool = True, hand_label: str = None):
        if show_hand:
            label = hand_label if hand_label else "Your hand"
            print(f"{label}: {', '.join(cards)}")

        while True:
            prompt = "Action (hit/stand"
            if can_double:
                prompt += "/double"
            if can_split:
                prompt += "/split"
            prompt += "): "

            try:
                choice = input(prompt).strip().lower()
            except KeyboardInterrupt:
                raise

            if choice == "hit":
                return "hit"
            if choice == "stand":
                return "stand"
            if can_double and choice == "double":
                return "double"
            if can_split and choice == "split":
                return "split"

            if can_double and can_split:
                print("Please type 'hit', 'stand', 'double', or 'split'.")
            elif can_double:
                print("Please type 'hit', 'stand', or 'double'.")
            elif can_split:
                print("Please type 'hit', 'stand', or 'split'.")
            else:
                print("Please type 'hit' or 'stand'.")






if __name__ == "__main__":
    client = BlackijeckyClient()
    client.start()
