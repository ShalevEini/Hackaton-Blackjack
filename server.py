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
        self.server_name = "Team_Dealer_King"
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
        
        player_cards = [deck.pop(), deck.pop()]
        dealer_cards = [deck.pop(), deck.pop()]
        
        def send_card(result_status, card_tuple):
            # card_tuple is (rank, suit)
            pkt = Packet.pack_server_payload(result_status, card_tuple[0], card_tuple[1])
            conn.sendall(pkt)

        # 1. Initial Deal
        send_card(RESULT_ACTIVE, player_cards[0]) 
        send_card(RESULT_ACTIVE, player_cards[1])
        send_card(RESULT_ACTIVE, dealer_cards[0]) # Dealer visible card
        
        player_sum = self.calculate_sum(player_cards)
        print(f"[DEBUG] Player sum after deal: {player_sum}")
        
        # 2. Player Turn
        while player_sum < 21:
            try:
                data = self.recv_all(conn, 10)
                if not data: return "loss"
                decision = Packet.unpack_client_payload(data)
                
                if decision == CMD_HIT:
                    new_card = deck.pop()
                    player_cards.append(new_card)
                    player_sum = self.calculate_sum(player_cards)
                    print(f"[DEBUG] Player drew {new_card}, sum now: {player_sum}")
                    if player_sum > 21:
                        send_card(RESULT_LOSS, new_card)
                        return "dealer"
                    send_card(RESULT_ACTIVE, new_card)
                elif decision == CMD_STAND:
                    break
                else:
                    break # Invalid input
            except:
                return "loss"

        winner = ""
        
        # 3. Dealer Turn
        send_card(RESULT_ACTIVE, dealer_cards[1]) # Reveal hidden
        dealer_sum = self.calculate_sum(dealer_cards)
        
        while dealer_sum < 17:
            new_card = deck.pop()
            dealer_cards.append(new_card)
            dealer_sum = self.calculate_sum(dealer_cards)
            send_card(RESULT_ACTIVE, new_card)
        
        # 4. Determine Winner
        res_code = 0
        if dealer_sum > 21:
            res_code = RESULT_WIN 
            winner = "win"
        elif player_sum > dealer_sum:
            res_code = RESULT_WIN
            winner = "win"
        elif dealer_sum > player_sum:
            res_code = RESULT_LOSS
            winner = "dealer"
        else:
            res_code = RESULT_TIE
            winner = "tie"
            
        pkt = Packet.pack_server_payload(res_code, 0, 0)
        conn.sendall(pkt)

        return winner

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