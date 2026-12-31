import re
import socket
import struct
from typing import Dict, List

_STATUS_HUMAN_RE = re.compile(
    r'^#\s*(\d+)(?:\s+\d+)?\s+"(.*)"\s+'
    r'(STEAM_\d+:\d+:\d+|\[U:\d+:\d+\]|STEAM_ID_\w+)\s+'
    r'(\d+:\d+(?::\d+)?)\s+'
    r'(\d+)\s+'
    r'(\d+)\s+'
    r'(\S+)'
    r'(?:\s+(\d+))?'
    r'(?:\s+(\S+))?'
)


def format_duration(seconds: float) -> str:
    sec = max(0, int(seconds or 0))
    if sec < 60:
        return f"{sec}s"
    if sec < 3600:
        return f"{sec // 60}m"
    return f"{sec // 3600}h {(sec % 3600) // 60}m"


def _read_cstr(buf: bytes, pos: int) -> tuple:
    end = buf.find(b'\x00', pos)
    if end == -1:
        return buf[pos:].decode('utf-8', errors='replace'), len(buf)
    return buf[pos:end].decode('utf-8', errors='replace'), end + 1


def get_local_query_hosts() -> List[str]:
    """获取本机/容器候选查询地址（srcds_linux 在 Docker 中通常绑定到容器 eth0 IP 而非 127.0.0.1）。"""
    candidates = []
    try:
        host_ip = socket.gethostbyname(socket.gethostname())
        if host_ip and host_ip not in candidates:
            candidates.append(host_ip)
    except OSError:
        pass
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.connect(('10.255.255.255', 1))
            iface_ip = probe.getsockname()[0]
            if iface_ip and iface_ip not in candidates:
                candidates.append(iface_ip)
        finally:
            probe.close()
    except OSError:
        pass
    if '127.0.0.1' not in candidates:
        candidates.append('127.0.0.1')
    return candidates


def query_live_server(port_str: str) -> Dict:
    """通过 Source Engine 原生 UDP A2S 协议查询本地实例的实时地图与在线玩家。"""
    try:
        port = int(str(port_str).strip())
        if not (1 <= port <= 65535):
            return {}
    except (TypeError, ValueError):
        return {}

    info_req = b'\xff\xff\xff\xffTSource Engine Query\x00'
    for host in get_local_query_hosts():
        result = {}
        addr = (host, port)
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.25)
        try:
            # 1. A2S_INFO
            sock.sendto(info_req, addr)
            resp, _ = sock.recvfrom(4096)
            if len(resp) >= 9 and resp[:5] == b'\xff\xff\xff\xffA':
                challenge = resp[5:9]
                sock.sendto(info_req + challenge, addr)
                resp, _ = sock.recvfrom(4096)

            if len(resp) <= 6 or resp[:5] != b'\xff\xff\xff\xffI':
                continue

            pos = 6  # skip header + protocol byte
            hostname, pos = _read_cstr(resp, pos)
            map_name, pos = _read_cstr(resp, pos)
            _, pos = _read_cstr(resp, pos)  # folder
            _, pos = _read_cstr(resp, pos)  # game
            if pos + 5 <= len(resp):
                pos += 2  # app id
                players_count = int(resp[pos])
                max_players = int(resp[pos + 1])
                bots_count = int(resp[pos + 2])
                result['hostname'] = hostname
                result['map'] = map_name
                result['players_online'] = max(0, players_count - bots_count) if bots_count <= players_count else players_count
                result['maxplayers'] = str(max_players)

            # 2. A2S_PLAYER
            try:
                sock.sendto(b'\xff\xff\xff\xffU\xff\xff\xff\xff', addr)
                p_resp, _ = sock.recvfrom(4096)
                if len(p_resp) >= 9 and p_resp[:5] == b'\xff\xff\xff\xffA':
                    p_challenge = p_resp[5:9]
                    sock.sendto(b'\xff\xff\xff\xffU' + p_challenge, addr)
                    p_resp, _ = sock.recvfrom(4096)

                if len(p_resp) >= 6 and p_resp[:5] == b'\xff\xff\xff\xffD':
                    count = p_resp[5]
                    pos = 6
                    players = []
                    for _ in range(count):
                        if pos >= len(p_resp):
                            break
                        slot_idx = p_resp[pos]
                        pos += 1
                        name, pos = _read_cstr(p_resp, pos)
                        if pos + 8 > len(p_resp):
                            break
                        score, duration = struct.unpack_from('<if', p_resp, pos)
                        pos += 8
                        if name:
                            players.append({
                                "id": slot_idx,
                                "userid": None,
                                "name": name,
                                "steam_id": "-",
                                "ping": None,
                                "score": score,
                                "connected": format_duration(duration),
                            })
                    result['players'] = players
            except OSError:
                pass

            return result
        except OSError:
            continue
        finally:
            sock.close()

    return {}


def parse_status_output(lines: list) -> Dict:
    """解析 L4D2 控制台 status 命令输出，提取真实在线人类玩家（含 userid、SteamID、延迟、时长与 IP）。"""
    if not lines:
        return {"parsed": False, "players": []}

    start_idx = 0
    for idx, line in enumerate(lines):
        s = line.strip()
        if s.startswith('hostname:') or s.startswith('# userid'):
            if s.startswith('hostname:'):
                start_idx = idx
    block = lines[start_idx:]

    parsed = False
    hostname = None
    map_name = None
    humans = None
    maxplayers = None
    players = []

    for line in block:
        s = line.strip()
        if not s:
            continue
        if s.startswith('hostname:'):
            hostname = s.split(':', 1)[1].strip()
            parsed = True
            continue
        m_map = re.match(r'^map\s*:\s*(\S+)', s)
        if m_map:
            map_name = m_map.group(1)
            parsed = True
            continue
        m_players = re.match(r'^players\s*:\s*(\d+)\s+humans?,\s*(\d+)\s+bots?\s*\((\d+)\s+max\)', s)
        if m_players:
            humans = int(m_players.group(1))
            maxplayers = m_players.group(3)
            parsed = True
            continue
        if s.startswith('# userid') or s == '#end':
            parsed = True
            continue
        if s.startswith('#'):
            if re.search(r'"\s+BOT\b', s):
                parsed = True
                continue
            m_human = _STATUS_HUMAN_RE.match(s)
            if m_human:
                parsed = True
                userid = int(m_human.group(1))
                name = m_human.group(2)
                steam_id = m_human.group(3)
                connected = m_human.group(4)
                ping = int(m_human.group(5))
                loss = int(m_human.group(6))
                state = m_human.group(7)
                adr = m_human.group(9) or ''
                ip_addr = adr.split(':')[0] if ':' in adr else adr
                players.append({
                    "id": userid,
                    "userid": userid,
                    "name": name,
                    "steam_id": steam_id,
                    "ping": ping,
                    "loss": loss,
                    "state": state,
                    "connected": connected,
                    "ip": ip_addr,
                })

    result: Dict = {
        "parsed": parsed,
        "players": players,
    }
    if hostname:
        result["hostname"] = hostname
    if map_name:
        result["map"] = map_name
    if humans is not None:
        result["players_online"] = humans
    if maxplayers:
        result["maxplayers"] = maxplayers
    return result


def merge_a2s_with_cached_players(a2s_players: list, cached_players: list) -> list:
    """后台 A2S 轮询刷新时保留此前通过 status 获取的 SteamID/userid/ping 信息。"""
    by_name = {}
    for p in (cached_players or []):
        if isinstance(p, dict) and p.get('name'):
            by_name[p['name']] = p

    merged = []
    for p in a2s_players:
        prev = by_name.get(p.get('name'))
        if prev and prev.get('steam_id') and prev.get('steam_id') != '-':
            merged.append({
                **p,
                "userid": prev.get("userid"),
                "steam_id": prev.get("steam_id", "-"),
                "ping": prev.get("ping"),
                "ip": prev.get("ip", ""),
            })
        else:
            merged.append(p)
    return merged
