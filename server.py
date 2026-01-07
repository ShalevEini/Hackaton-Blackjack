import socket
import threading
import time
import random
from protocol import *

# ANSI Colors for fun output
GREEN = "\033[92m"
RED = "\033[91m"
RESET = "\033[0m"
CYAN = "\033[96m"

class BlackijeckyServer:
    def __init__(self):
        self.tcp_port = 0 # Will be assigned by OS
        self.server_name = "Team_Dealer_King [SPLIT]"
        self.running = True

        # Setup TCP Socket
        self.tcp_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.tcp_socket.bind(('', 0)) # Bind to ephemeral port
        self.tcp_port = self.tcp_socket.getsockname()[1]
        self.tcp_socket.listen(5)

        print(f"{GREEN}Server started, listening on IP address {self.get_local_ip()}:{self.tcp_port}{RESET}")

    def get_local_ip(self):
        try:
            host = socket.gethostname()
            ip = socket.gethostbyname(host)
            if ip.startswith("127."):
                # Fallback: bind trick without external IP
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.bind(("", 0))
                ip = socket.gethostbyname(host)
                s.close()
            return ip
        except:
            return "127.0.0.1"


    def broadcast_offers(self):
        """Sends UDP offers every 1 second"""
        udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        udp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        
        packet = Packet.pack_offer(self.tcp_port, self.server_name)
        
        while self.running:
            try:
                udp_socket.sendto(packet, ('<broadcast>', UDP_PORT))
                time.sleep(1)
            except Exception as e:
                print(f"Broadcast error: {e}")

    def recv_all(self, conn, n):
        data = b''
        while len(data) < n:
            packet = conn.recv(n - len(data))
            if not packet:
                return None
            data += packet
        return data

    def handle_client(self, conn, addr):
        try:
            # Receive Request
            data = self.recv_all(conn, 38)
            unpacked = Packet.unpack_request(data)
            if not unpacked:
                print(f"Invalid request from {addr}")
                conn.close()
                return

            num_rounds, team_name = unpacked
            print(f"Client {team_name} connected from {addr}, requesting {num_rounds} rounds.")

            wins = 0
            draws = 0

            for i in range(num_rounds):
                result = self.play_round(conn, i+1)
                if result == "win":
                    wins += 1
                elif result == "tie":
                    draws += 1

            print(f"Finished serving {team_name}.")

            time.sleep(1.0)
            conn.close()

        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, OSError) as e:
            # Client disconnected abruptly (Ctrl+C, crash, etc.)
            print(f"Client {addr} disconnected abruptly.")
            try:
                conn.close()
            except:
                pass

        except Exception as e:
            print(f"Error handling client {addr}: {e}")
            try:
                conn.close()
            except:
                pass


    def get_card_value(self, rank):
        if rank == 1: return 11 # Ace
        if rank >= 10: return 10 # J, Q, K, 10
        return rank

    def play_round(self, conn, round_num):
        deck = [(r, s) for r in range(1, 14) for s in range(4)]
        random.shuffle(deck)

        # Deal initial cards
        player_card1 = deck.pop()
        player_card2 = deck.pop()
        dealer_cards = [deck.pop(), deck.pop()]  # up + hidden

        split_done = False
        hands = [[player_card1, player_card2]]
        hand_done = [False]
        active_hand = 0

        def send_player_card(hand_id, card_tuple, status=RESULT_ACTIVE):
            rank, suit = card_tuple
            suit_encoded = suit
            if split_done:
                suit_encoded = suit | (hand_id << 2)  # hand 0 => 0..3, hand 1 => 4..7
            pkt = Packet.pack_server_payload(status, rank, suit_encoded)
            conn.sendall(pkt)

        def send_dealer_card(card_tuple, status=RESULT_ACTIVE):
            rank, suit = card_tuple
            pkt = Packet.pack_server_payload(status, rank, suit)
            conn.sendall(pkt)

        # 1) Initial Deal
        send_player_card(0, player_card1)
        send_player_card(0, player_card2)
        send_dealer_card(dealer_cards[0])  # visible

        # 2) Player Phase (supports split + two hands)
        while True:
            # Move to next active hand
            while active_hand < len(hands) and hand_done[active_hand]:
                active_hand += 1

            if active_hand >= len(hands):
                break  # all hands done

            # If we're in split and the current hand has only 1 card, give it its 2nd card automatically
            if split_done and len(hands[active_hand]) == 1:
                c = deck.pop()
                hands[active_hand].append(c)
                send_player_card(active_hand, c)
                continue

            current_sum = self.calculate_sum(hands[active_hand])

            # Auto-finish if bust or 21 (no need to wait for a decision)
            if current_sum >= 21:
                hand_done[active_hand] = True
                continue

            # Receive decision
            data = self.recv_all(conn, 10)
            if not data:
                return "loss"

            decision = Packet.unpack_client_payload(data)

            # SPLIT: only allowed before split, only with exactly 2 cards, same rank
            if (decision == CMD_SPLIT and (not split_done)
                    and len(hands[active_hand]) == 2
                    and hands[active_hand][0][0] == hands[active_hand][1][0]):
                split_done = True
                a, b = hands[active_hand][0], hands[active_hand][1]
                hands = [[a], [b]]
                hand_done = [False, False]
                active_hand = 0

                # Give 2nd card to hand 0 immediately (hand 1 will get its 2nd card by the auto logic above)
                c = deck.pop()
                hands[0].append(c)
                send_player_card(0, c)
                continue

            if decision == CMD_HIT:
                c = deck.pop()
                hands[active_hand].append(c)
                new_sum = self.calculate_sum(hands[active_hand])

                if new_sum > 21:
                    # Send bust card as LOSS immediately (nice UX)
                    send_player_card(active_hand, c, status=RESULT_LOSS)
                    hand_done[active_hand] = True
                    continue

                send_player_card(active_hand, c, status=RESULT_ACTIVE)
                continue

            # Treat anything else as STAND
            hand_done[active_hand] = True
            active_hand += 1

        # ---------------------------------------------------------
        # FIX (per assignment): If ALL player hands are bust -> end now.
        # Dealer must NOT draw / reveal in this case.
        # ---------------------------------------------------------
        def is_bust(hand):
            return self.calculate_sum(hand) > 21

        all_bust = all(is_bust(h) for h in hands)

        if all_bust:
            if not split_done:
                # Single hand: send final result and end
                pkt = Packet.pack_server_payload(RESULT_LOSS, 0, 0)
                conn.sendall(pkt)
            else:
                # Split: send per-hand final results and end
                for hid in range(len(hands)):
                    pkt = Packet.pack_server_payload(RESULT_LOSS, 0, (hid << 2))
                    conn.sendall(pkt)
            return "done"

        # 3) Dealer Turn (only if at least one hand did NOT bust)
        send_dealer_card(dealer_cards[1])  # reveal hidden
        dealer_sum = self.calculate_sum(dealer_cards)

        while dealer_sum < 17:
            new_card = deck.pop()
            dealer_cards.append(new_card)
            dealer_sum = self.calculate_sum(dealer_cards)
            send_dealer_card(new_card)

        # 4) Determine results per hand
        def hand_result(hand_sum):
            if hand_sum > 21:
                return RESULT_LOSS
            if dealer_sum > 21:
                return RESULT_WIN
            if hand_sum > dealer_sum:
                return RESULT_WIN
            if hand_sum < dealer_sum:
                return RESULT_LOSS
            return RESULT_TIE

        results = [hand_result(self.calculate_sum(h)) for h in hands]

        # 5) Send results
        if not split_done:
            pkt = Packet.pack_server_payload(results[0], 0, 0)
            conn.sendall(pkt)
        else:
            for hid, res_code in enumerate(results):
                pkt = Packet.pack_server_payload(res_code, 0, (hid << 2))
                conn.sendall(pkt)

        return "done"




    def calculate_sum(self, cards):
        total = 0
        for r, s in cards:
            total += self.get_card_value(r)  # Ace is always 11
        return total


    def start(self):
        t_broadcast = threading.Thread(target=self.broadcast_offers, daemon=True)
        t_broadcast.start()
        
        while self.running:
            try:
                conn, addr = self.tcp_socket.accept()
                t_client = threading.Thread(target=self.handle_client, args=(conn, addr))
                t_client.start()
            except KeyboardInterrupt:
                self.running = False

if __name__ == "__main__":
    server = BlackijeckyServer()
    server.start()