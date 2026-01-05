import socket
import struct
import sys
from protocol import *

# ANSI Colors for fun output
MAGENTA = "\033[95m"
YELLOW = "\033[93m"
RESET = "\033[0m"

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
        
        udp_socket.bind(('', UDP_PORT))
        
        while True:
            try:
                data, addr = udp_socket.recvfrom(1024)
                offer = Packet.unpack_offer(data)
                
                if offer:
                    server_tcp_port, server_name = offer
                    print(f"Received offer from {addr[0]}")
                    self.connect_and_play(addr[0], server_tcp_port)
                    # After finishing, return to listening state
                    print("Client started, listening for offer requests...")
            except Exception as e:
                print(f"Error in listener loop: {e}")

    def connect_and_play(self, server_ip, server_port):
        try:
            # 2. Connect via TCP
            tcp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            tcp_sock.connect((server_ip, server_port))
            
            # 3. Ask user for rounds
            try:
                user_input = input(f"Connected to '{server_ip}'. How many rounds to play? ")
                rounds = int(user_input)
            except:
                rounds = 1
                
            # 4. Send Request
            req_pkt = Packet.pack_request(rounds, self.team_name)
            tcp_sock.sendall(req_pkt)
            
            wins = 0
            
            # Play Rounds
            for i in range(rounds):
                print(f"\n--- Round {i+1} ---")
                res = self.play_round(tcp_sock)
                if res == "win": wins += 1
            
            # Finished stats
            print(f"{MAGENTA}Finished playing {rounds} rounds, win rate: {wins/rounds:.2f}{RESET}")
            tcp_sock.close()
            
        except Exception as e:
            print(f"Connection error: {e}")

    # Helper to handle TCP stream fragmentation
    def recv_all(self, sock, n):
        data = b''
        while len(data) < n:
            packet = sock.recv(n - len(data))
            if not packet:
                return None
            data += packet
        return data

    def play_round(self, sock):
        player_cards = []
        dealer_cards = []
        my_turn = True
        
        cards_received_count = 0
        
        while True:
            # Read exactly 9 bytes (Header + Payload size) to avoid merging packets
            # 4 (cookie) + 1 (type) + 1 (result) + 2 (rank) + 1 (suit) = 9 bytes
            data = self.recv_all(sock, 9)
            
            if not data: break
            
            try:
                result, rank, suit = Packet.unpack_server_payload(data)
            except:
                break

            # It is a card or just a status update
            if rank != 0:
                card_str = f"{RANKS[rank]}{SUITS[suit]}"
                cards_received_count += 1
                
                if my_turn:
                    if cards_received_count <= 2:
                        player_cards.append(card_str)
                        print(f"You received: {card_str}")
                    elif cards_received_count == 3:
                        dealer_cards.append(card_str)
                        print(f"Dealer received: {card_str}")
                        
                        # After initial deal (2 player, 1 dealer), we must decide
                        if result == RESULT_ACTIVE:
                            decision = self.make_decision(player_cards)
                            if decision == "hit":
                                sock.sendall(Packet.pack_client_payload(CMD_HIT))
                            else:
                                sock.sendall(Packet.pack_client_payload(CMD_STAND))
                                my_turn = False # We passed turn to dealer
                    else:
                        player_cards.append(card_str)
                        print(f"You received: {card_str}")
                        if result == RESULT_ACTIVE:
                            decision = self.make_decision(player_cards)
                            if decision == "hit":
                                sock.sendall(Packet.pack_client_payload(CMD_HIT))
                            else:
                                sock.sendall(Packet.pack_client_payload(CMD_STAND))
                                my_turn = False
                else:
                    # Dealer's turn, we are just watching cards come in
                    dealer_cards.append(card_str)
                    print(f"Dealer drew: {card_str}")

            if result != RESULT_ACTIVE:
                if result == RESULT_WIN:
                    print(f"{YELLOW}Result: You Won!{RESET}")
                    return "win"
                elif result == RESULT_LOSS:
                    print(f"{YELLOW}Result: You Lost!{RESET}")
                    return "loss"
                elif result == RESULT_TIE:
                    print(f"{YELLOW}Result: Tie!{RESET}")
                    return "tie"

    def make_decision(self, cards):
        print(f"Your hand: {', '.join(cards)}")
        while True:
            choice = input("Action (hit/stand): ").strip().lower()
            if choice == 'hit': return 'hit'
            if choice == 'stand': return 'stand'

if __name__ == "__main__":
    client = BlackijeckyClient()
    client.start()