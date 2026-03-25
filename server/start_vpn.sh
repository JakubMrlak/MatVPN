#!/bin/bash
echo "[*] Startuju VPN server..."
# 1. Aktivace IP Forwardingu
sudo sysctl -w net.ipv4.ip_forward=1

# 2. Vyčištění starých pravidel (prevence chyb)
sudo iptables -t nat -F
sudo iptables -F FORWARD

# 3. Nastavení NATu (Maskování)
sudo iptables -t nat -A POSTROUTING -o enp3s0 -j MASQUERADE
sudo iptables -A FORWARD -i wg0 -j ACCEPT
sudo iptables -A FORWARD -o wg0 -m state --state RELATED,ESTABLISHED -j ACCEPT

# 4. Restart WireGuard rozhraní
sudo ip link delete wg0 2>/dev/null
sudo ip link add dev wg0 type wireguard
sudo ip addr add 10.0.0.1/24 dev wg0
sudo wg set wg0 private-key /etc/wireguard/server.key listen-port 51820
sudo ip link set up dev wg0

echo "VPN by měla nyní fungovat."
