import struct

# Network Constants
UDP_PORT = 13122          # [cite: 114]
MAGIC_COOKIE = 0xabcddcba # [cite: 87]
MSG_TYPE_OFFER = 0x2      # [cite: 88]
MSG_TYPE_REQUEST = 0x3    # [cite: 93]
MSG_TYPE_PAYLOAD = 0x4    # [cite: 99]

# Game Constants
RESULT_WIN = 0x3        # [cite: 101]
RESULT_LOSS = 0x2       # [cite: 101]
RESULT_TIE = 0x1        # [cite: 101]
RESULT_ACTIVE = 0x0     # [cite: 101]

CMD_HIT = b"Hittt"      # [cite: 100] - Explicitly "Hittt" (5 chars)
CMD_STAND = b"Stand"    # [cite: 100]
CMD_SPLIT = b"Split"    # 5 bytes, fits the protocol decision field


class Packet:
    @staticmethod
    def pack_offer(tcp_port, server_name):
        # [cite: 85-90] Cookie(4), Type(1), Port(2), Name(32)
        name_bytes = server_name.encode('utf-8')[:32].ljust(32, b'\0')
        return struct.pack('!IBH32s', MAGIC_COOKIE, MSG_TYPE_OFFER, tcp_port, name_bytes)

    @staticmethod
    def unpack_offer(data):
        try:
            cookie, m_type, tcp_port, name_bytes = struct.unpack('!IBH32s', data)
            if cookie != MAGIC_COOKIE or m_type != MSG_TYPE_OFFER:
                return None
            return tcp_port, name_bytes.decode('utf-8').strip('\0')
        except:
            return None

    @staticmethod
    def pack_request(num_rounds, team_name):
        # [cite: 91-95] Cookie(4), Type(1), Rounds(1), Name(32)
        name_bytes = team_name.encode('utf-8')[:32].ljust(32, b'\0')
        return struct.pack('!IBB32s', MAGIC_COOKIE, MSG_TYPE_REQUEST, num_rounds, name_bytes)

    @staticmethod
    def unpack_request(data):
        try:
            cookie, m_type, rounds, name_bytes = struct.unpack('!IBB32s', data)
            if cookie != MAGIC_COOKIE or m_type != MSG_TYPE_REQUEST:
                return None
            return rounds, name_bytes.decode('utf-8').strip('\0')
        except:
            return None

    @staticmethod
    def pack_client_payload(decision):
        # [cite: 96-100] Cookie(4), Type(1), Decision(5)
        # Decision must be "Hittt" or "Stand"
        return struct.pack('!IB5s', MAGIC_COOKIE, MSG_TYPE_PAYLOAD, decision)

    @staticmethod
    def unpack_client_payload(data):
        try:
            cookie, m_type, decision = struct.unpack('!IB5s', data)
            if cookie != MAGIC_COOKIE or m_type != MSG_TYPE_PAYLOAD:
                return None
            return decision
        except:
            return None

    @staticmethod
    def pack_server_payload(result, rank, suit):
        # [cite: 96, 101-103] Cookie(4), Type(1), Result(1), Rank(2), Suit(1)
        # Rank 1-13, Suit 0-3
        return struct.pack('!IBBHB', MAGIC_COOKIE, MSG_TYPE_PAYLOAD, result, rank, suit)

    @staticmethod
    def unpack_server_payload(data):
        try:
            cookie, m_type, result, rank, suit = struct.unpack('!IBBHB', data)
            if cookie != MAGIC_COOKIE or m_type != MSG_TYPE_PAYLOAD:
                return None
            return result, rank, suit
        except:
            return None