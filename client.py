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
                    self.connect_and_play(addr[0], server_tcp_port)
                    print("Client started, listening for offer requests...")

            except KeyboardInterrupt:
                print("\nClient shutting down.")
                return
            except Exception as e:
                print(f"Error in listener loop: {e}")





    def connect_and_play(self, server_ip, server_port):
        tcp_sock = None
        balance_cents = 10000  # $100.00 at start of each session

        def fmt_money(cents: int) -> str:
            return f"${cents/100:.2f}"

        try:
            print(f"Connected to '{server_ip}:{server_port}'.")
            print()

            # Ask user for a VALID number of rounds (1..255)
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

            # Connect via TCP (after we already know rounds is valid)
            tcp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            tcp_sock.connect((server_ip, server_port))

            # Send Request
            req_pkt = Packet.pack_request(rounds, self.team_name)
            tcp_sock.sendall(req_pkt)

            wins = 0
            rounds_played = 0

            for i in range(rounds):
                if balance_cents <= 0:
                    print(f"{YELLOW}You are out of money. Ending session.{RESET}")
                    break

                # Ask bet for this round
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
                res, natural_blackjack, bet_used_cents = self.play_round(tcp_sock, bet_cents, balance_cents)
                rounds_played += 1

                # Update balance by outcome (net change)
                if res == "win":
                    if natural_blackjack:
                        profit = (bet_cents * 3) // 2  # 3:2 payout ONLY for natural blackjack
                    else:
                        profit = bet_used_cents
                    balance_cents += profit
                    wins += 1

                elif res == "loss":
                    balance_cents -= bet_used_cents

                # tie => no change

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
            packet = sock.recv(n - len(data))
            if not packet:
                return None
            data += packet
        return data

    def play_round(self, sock, bet_cents: int, balance_cents: int):
        player_cards = []
        dealer_cards = []
        my_turn = True

        cards_received_count = 0
        player_sum = 0
        natural_blackjack = False
        blackjack_announced = False
        player_cards_count = 0

        bet_used_cents = bet_cents
        doubled = False
        double_pending = False  # after choosing double, we wait for exactly 1 card then auto-stand if needed

        def card_value(rank):
            # Ace is always 11 in this game
            if rank == 1:
                return 11
            if rank >= 10:
                return 10
            return rank

        def format_card(rank, suit):
            card = f"{RANKS[rank]}{SUITS[suit]}"
            if suit in (0, 1):  # ♥ ♦ in red
                return f"{RED}{card}{RESET}"
            return card

        def announce_blackjack_if_needed():
            nonlocal blackjack_announced
            if (not blackjack_announced) and natural_blackjack:
                print(f"{BJ}╔══════════════╗{RESET}")
                print(f"{BJ}║  BLACKJACK!  ║{RESET}")
                print(f"{BJ}╚══════════════╝{RESET}")
                blackjack_announced = True

        while True:
            data = self.recv_all(sock, 9)
            if not data:
                return "loss", natural_blackjack, bet_used_cents

            unpacked = Packet.unpack_server_payload(data)
            if not unpacked:
                return "loss", natural_blackjack, bet_used_cents

            result, rank, suit = unpacked

            if rank != 0:
                card_str = format_card(rank, suit)
                cards_received_count += 1

                if my_turn:
                    # Player initial 2 cards
                    if cards_received_count <= 2:
                        player_cards.append(card_str)
                        player_cards_count += 1
                        player_sum += card_value(rank)
                        print(f"You received: {card_str}")

                        # Natural blackjack detection (ONLY after 2nd player card)
                        if player_cards_count == 2 and player_sum == 21:
                            natural_blackjack = True
                            announce_blackjack_if_needed()
                            my_turn = False  # no decisions after blackjack

                        if player_sum >= 21:
                            my_turn = False

                    # Dealer visible card (3rd overall) - main decision point
                    elif cards_received_count == 3:
                        dealer_cards.append(card_str)
                        print(f"Dealer received: {card_str}")

                        if my_turn and result == RESULT_ACTIVE and player_sum < 21:
                            can_double = (
                                player_cards_count == 2
                                and (not natural_blackjack)
                                and (not doubled)
                                and (2 * bet_cents <= balance_cents)
                            )
                            decision = self.make_decision(player_cards, can_double)

                            if decision == "hit":
                                sock.sendall(Packet.pack_client_payload(CMD_HIT))

                            elif decision == "stand":
                                sock.sendall(Packet.pack_client_payload(CMD_STAND))
                                my_turn = False

                            elif decision == "double":
                                doubled = True
                                bet_used_cents = 2 * bet_cents
                                double_pending = True
                                print(f"{CYAN}Doubling down! Bet is now ${bet_used_cents/100:.2f}{RESET}")
                                sock.sendall(Packet.pack_client_payload(CMD_HIT))
                            else:
                                sock.sendall(Packet.pack_client_payload(CMD_STAND))
                                my_turn = False

                    # Player hit cards after that
                    else:
                        player_cards.append(card_str)
                        player_cards_count += 1
                        player_sum += card_value(rank)
                        print(f"You received: {card_str}")

                        if double_pending:
                            # This is the ONE card granted by double down
                            double_pending = False

                            # If still active and player_sum < 21, auto-stand.
                            # If result is already LOSS/WIN/TIE (e.g., bust), we MUST NOT send stand,
                            # and we MUST allow the bottom "result != ACTIVE" check to run.
                            if result == RESULT_ACTIVE and player_sum < 21:
                                sock.sendall(Packet.pack_client_payload(CMD_STAND))

                            my_turn = False  # after double, no more player decisions

                        else:
                            if player_sum >= 21:
                                my_turn = False
                            else:
                                if result == RESULT_ACTIVE:
                                    # After a hit, double is no longer allowed
                                    decision = self.make_decision(player_cards, can_double=False)
                                    if decision == "hit":
                                        sock.sendall(Packet.pack_client_payload(CMD_HIT))
                                    else:
                                        sock.sendall(Packet.pack_client_payload(CMD_STAND))
                                        my_turn = False

                else:
                    dealer_cards.append(card_str)
                    print(f"Dealer drew: {card_str}")

            # Round finished (IMPORTANT: must run even after double_pending card)
            if result != RESULT_ACTIVE:
                if result == RESULT_WIN:
                    print(f"{YELLOW}Result: You Won!{RESET}")
                    return "win", natural_blackjack, bet_used_cents
                elif result == RESULT_LOSS:
                    print(f"{YELLOW}Result: You Lost!{RESET}")
                    return "loss", natural_blackjack, bet_used_cents
                elif result == RESULT_TIE:
                    print(f"{YELLOW}Result: Tie!{RESET}")
                    return "tie", natural_blackjack, bet_used_cents







    def make_decision(self, cards, can_double: bool):
        print(f"Your hand: {', '.join(cards)}")
        while True:
            try:
                prompt = "Action (hit/stand"
                if can_double:
                    prompt += "/double"
                prompt += "): "
                choice = input(prompt).strip().lower()
            except KeyboardInterrupt:
                raise  # handled in connect_and_play

            if choice == 'hit':
                return 'hit'
            if choice == 'stand':
                return 'stand'
            if can_double and choice == 'double':
                return 'double'

            if can_double:
                print("Please type 'hit', 'stand', or 'double'.")
            else:
                print("Please type 'hit' or 'stand'.")




if __name__ == "__main__":
    client = BlackijeckyClient()
    client.start()