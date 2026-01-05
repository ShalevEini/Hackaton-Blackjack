# Blackjack Network Game

A multiplayer Blackjack game implementation using Python sockets (TCP/UDP). This project demonstrates a client-server architecture where a server broadcasts its presence via UDP and handles game logic over TCP connections.

## Features

- **Service Discovery:** Server broadcasts availability using UDP.
- **TCP Connection:** Reliable game state management and communication.
- **Binary Protocol:** Custom binary protocol for efficient data transfer using Python's `struct` module.
- **Multi-threaded Server:** Handles multiple clients concurrently.
- **Interactive Client:** Command-line interface for players to Hit or Stand.

## Project Structure

- `server.py`: The game server. Manages game state, deals cards, and handles client connections.
- `client.py`: The game client. Listens for server offers, connects, and provides the user interface.
- `protocol.py`: Shared definitions for network constants, packet structures, and serialization logic.

## Protocol Details

The communication relies on a custom binary protocol:

- **Magic Cookie:** `0xabcddcba` (Validation)
- **Message Types:** Offer (0x2), Request (0x3), Payload (0x4)
- **Game Logic:** Server manages the deck and rules; Client renders the state and sends decisions.