import os
import re
import struct
import threading
from typing import Dict, List, Optional, Tuple

VPK_SIGNATURE = 0x55AA1234
MAX_VPK_TREE_BYTES = 64 * 1024 * 1024
MAX_VPK_TEXT_FILE_BYTES = 2 * 1024 * 1024

# 参照 l4d2_map_vote.sp g_smExclude 排除非正式游玩任务
EXCLUDED_MISSIONS = {
    'credits',
    'holdoutchallenge',
    'holdouttraining',
    'parishdash',
    'shootzones',
}

# 排除非正式游玩的独立官方测试/教学 bsp
EXCLUDED_LOOSE_BSPS = {
    'credits',
    'curling_stadium',
    'tutorial_standards',
    'tutorial_standards_vs',
    'c5m1_waterfront_sndscape',
}

_CJK_RE = re.compile(r'[\u4e00-\u9fff]')
_COND_TAG_RE = re.compile(r'^\[.*\]$')

_CACHE_LOCK = threading.Lock()
_VPK_METADATA_CACHE: Dict[str, Tuple[Tuple[int, int], dict]] = {}
_PHRASES_CACHE: Dict[str, Tuple[Tuple[int, int], Dict[str, Dict[str, str]]]] = {}


# 完整的求生之路2全部 14 张官方战役及各模式章节字典（对应 builtin=1）
OFFICIAL_CAMPAIGNS: List[dict] = [
    {
        "id": "L4D2C1",
        "title_zh": "死亡中心",
        "title_en": "Dead Center",
        "chapters": [
            ("c1m1_hotel", "1: 酒店", "1: Hotel"),
            ("c1m2_streets", "2: 街道", "2: Streets"),
            ("c1m3_mall", "3: 购物中心", "3: Mall"),
            ("c1m4_atrium", "4: 中厅", "4: Atrium"),
        ],
        "survival": [
            ("c1m2_streets", "街道：枪店", "Streets: Gun Shop"),
            ("c1m4_atrium", "购物中心中厅", "Mall Atrium"),
        ],
        "scavenge": [
            ("c1m4_atrium", "购物中心中厅", "Mall Atrium"),
        ],
    },
    {
        "id": "L4D2C2",
        "title_zh": "黑色狂欢节",
        "title_en": "Dark Carnival",
        "chapters": [
            ("c2m1_highway", "1: 高速公路", "1: Highway"),
            ("c2m2_fairgrounds", "2: 游乐场", "2: Fairground"),
            ("c2m3_coaster", "3: 过山车", "3: Coaster"),
            ("c2m4_barns", "4: 谷仓", "4: Barns"),
            ("c2m5_concert", "5: 音乐会", "5: Concert"),
        ],
        "survival": [
            ("c2m1_highway", "高速公路：汽车旅馆", "Motel"),
            ("c2m4_barns", "谷仓：体育场大门", "Stadium Gate"),
            ("c2m5_concert", "音乐会舞台", "Concert"),
        ],
        "scavenge": [
            ("c2m1_highway", "高速公路：汽车旅馆", "Motel"),
        ],
    },
    {
        "id": "L4D2C3",
        "title_zh": "沼泽激战",
        "title_en": "Swamp Fever",
        "chapters": [
            ("c3m1_plankcountry", "1: 乡村", "1: Plank Country"),
            ("c3m2_swamp", "2: 沼泽", "2: Swamp"),
            ("c3m3_shantytown", "3: 贫民窟", "3: Shantytown"),
            ("c3m4_plantation", "4: 种植园", "4: Plantation"),
        ],
        "survival": [
            ("c3m1_plankcountry", "乡村：鳄鱼村", "Gator Village"),
            ("c3m3_shantytown", "贫民窟", "Shantytown"),
            ("c3m4_plantation", "种植园", "Plantation"),
        ],
        "scavenge": [
            ("c3m1_plankcountry", "乡村", "Plank Country"),
        ],
    },
    {
        "id": "L4D2C4",
        "title_zh": "暴风骤雨",
        "title_en": "Hard Rain",
        "chapters": [
            ("c4m1_milltown_a", "1: 密尔城", "1: Milltown"),
            ("c4m2_sugarmill_a", "2: 糖厂", "2: Sugar Mill"),
            ("c4m3_sugarmill_b", "3: 逃离糖厂", "3: Mill Escape"),
            ("c4m4_milltown_b", "4: 重返小镇", "4: Return to Town"),
            ("c4m5_milltown_escape", "5: 逃离小镇", "5: Town Escape"),
        ],
        "survival": [
            ("c4m1_milltown_a", "汉堡坦克餐厅", "Burger Tank"),
            ("c4m2_sugarmill_a", "糖厂", "Sugar Mill"),
            ("c4m3_sugarmill_b", "甘蔗地", "Cane Field"),
        ],
        "scavenge": [
            ("c4m1_milltown_a", "密尔城", "Milltown"),
            ("c4m2_sugarmill_a", "糖厂", "Sugar Mill"),
            ("c4m3_sugarmill_b", "逃离糖厂", "Mill Escape"),
        ],
    },
    {
        "id": "L4D2C5",
        "title_zh": "教区",
        "title_en": "The Parish",
        "chapters": [
            ("c5m1_waterfront", "1: 码头", "1: Waterfront"),
            ("c5m2_park", "2: 公园", "2: Park"),
            ("c5m3_cemetery", "3: 墓地", "3: Cemetery"),
            ("c5m4_quarter", "4: 特区", "4: Quarter"),
            ("c5m5_bridge", "5: 大桥", "5: Bridge"),
        ],
        "survival": [
            ("c5m1_waterfront", "码头", "Waterfront"),
            ("c5m2_park", "巴士总站", "Bus Depot"),
            ("c5m3_cemetery", "墓地", "Cemetery"),
            ("c5m4_quarter", "特区花车", "Float"),
            ("c5m5_bridge", "大桥", "Bridge"),
        ],
        "scavenge": [
            ("c5m2_park", "公园", "Park"),
        ],
    },
    {
        "id": "L4D2C6",
        "title_zh": "短暂时刻",
        "title_en": "The Passing",
        "chapters": [
            ("c6m1_riverbank", "1: 河畔", "1: Riverbank"),
            ("c6m2_bedlam", "2: 地下通道", "2: Underground"),
            ("c6m3_port", "3: 港口", "3: Port"),
        ],
        "survival": [
            ("c6m1_riverbank", "河畔", "Riverbank"),
            ("c6m2_bedlam", "地下通道", "Underground"),
            ("c6m3_port", "港口", "Port"),
        ],
        "scavenge": [
            ("c6m1_riverbank", "河畔", "Riverbank"),
            ("c6m2_bedlam", "地下通道", "Underground"),
            ("c6m3_port", "港口", "Port"),
        ],
    },
    {
        "id": "L4D2C7",
        "title_zh": "牺牲",
        "title_en": "The Sacrifice",
        "chapters": [
            ("c7m1_docks", "1: 船坞", "1: Docks"),
            ("c7m2_barge", "2: 驳船", "2: Barge"),
            ("c7m3_port", "3: 港口", "3: Port"),
        ],
        "survival": [
            ("c7m1_docks", "火车车厢", "Train Car"),
            ("c7m2_barge", "驳船", "Barge"),
            ("c7m3_port", "港口", "Port"),
        ],
        "scavenge": [
            ("c7m1_docks", "砖厂", "Brick Factory"),
            ("c7m2_barge", "驳船", "Barge"),
        ],
    },
    {
        "id": "L4D2C8",
        "title_zh": "毫不留情",
        "title_en": "No Mercy",
        "chapters": [
            ("c8m1_apartment", "1: 公寓", "1: Apartments"),
            ("c8m2_subway", "2: 地铁", "2: Subway"),
            ("c8m3_sewers", "3: 下水道", "3: Sewers"),
            ("c8m4_interior", "4: 医院", "4: Hospital"),
            ("c8m5_rooftop", "5: 屋顶", "5: Rooftop"),
        ],
        "survival": [
            ("c8m2_subway", "发电机室", "Generator Room"),
            ("c8m3_sewers", "加油站", "Gas Station"),
            ("c8m4_interior", "医院", "Hospital"),
            ("c8m5_rooftop", "屋顶", "Rooftop"),
        ],
        "scavenge": [
            ("c8m1_apartment", "公寓", "Apartments"),
            ("c8m5_rooftop", "屋顶", "Rooftop"),
        ],
    },
    {
        "id": "L4D2C9",
        "title_zh": "坠机险途",
        "title_en": "Crash Course",
        "chapters": [
            ("c9m1_alleys", "1: 小巷", "1: The Alleys"),
            ("c9m2_lots", "2: 卡车停车场", "2: The Truck Depot Finale"),
        ],
        "survival": [
            ("c9m1_alleys", "大桥", "Bridge"),
            ("c9m2_lots", "卡车停车场", "Truck Depot"),
        ],
        "scavenge": [
            ("c9m1_alleys", "小巷", "The Alleys"),
            ("c9m2_lots", "卡车停车场", "Truck Depot"),
        ],
    },
    {
        "id": "L4D2C10",
        "title_zh": "死亡丧钟",
        "title_en": "Death Toll",
        "chapters": [
            ("c10m1_caves", "1: 收费公路", "1: The Turnpike"),
            ("c10m2_drainage", "2: 水沟", "2: The Drains"),
            ("c10m3_ranchhouse", "3: 教堂", "3: The Church"),
            ("c10m4_mainstreet", "4: 小镇", "4: The Town"),
            ("c10m5_houseboat", "5: 码头终局", "5: Boat House Finale"),
        ],
        "survival": [
            ("c10m2_drainage", "水沟", "Drains"),
            ("c10m3_ranchhouse", "教堂", "Church"),
            ("c10m4_mainstreet", "街道", "Street"),
            ("c10m5_houseboat", "码头", "Boat House"),
        ],
        "scavenge": [
            ("c10m3_ranchhouse", "教堂", "Church"),
        ],
    },
    {
        "id": "L4D2C11",
        "title_zh": "静寂时分",
        "title_en": "Dead Air",
        "chapters": [
            ("c11m1_greenhouse", "1: 温室", "1: The Greenhouse"),
            ("c11m2_offices", "2: 起重机", "2: The Crane"),
            ("c11m3_garage", "3: 建筑工地", "3: The Construction Site"),
            ("c11m4_terminal", "4: 航站楼", "4: The Terminal"),
            ("c11m5_runway", "5: 跑道终局", "5: Runway Finale"),
        ],
        "survival": [
            ("c11m2_offices", "起重机", "Crane"),
            ("c11m3_garage", "建筑工地", "Construction Site"),
            ("c11m4_terminal", "航站楼", "Terminal"),
            ("c11m5_runway", "跑道", "Runway"),
        ],
        "scavenge": [
            ("c11m4_terminal", "航站楼", "Terminal"),
        ],
    },
    {
        "id": "L4D2C12",
        "title_zh": "嗜血丰收",
        "title_en": "Blood Harvest",
        "chapters": [
            ("c12m1_hilltop", "1: 森林", "1: The Woods"),
            ("c12m2_traintunnel", "2: 隧道", "2: The Tunnel"),
            ("c12m3_bridge", "3: 大桥", "3: The Bridge"),
            ("c12m4_barn", "4: 火车站", "4: The Train Station"),
            ("c12m5_cornfield", "5: 农舍终局", "5: Farmhouse Finale"),
        ],
        "survival": [
            ("c12m2_traintunnel", "仓库", "Warehouse"),
            ("c12m3_bridge", "大桥", "Bridge"),
            ("c12m5_cornfield", "农舍", "Farmhouse"),
        ],
        "scavenge": [
            ("c12m5_cornfield", "农舍", "Farmhouse"),
        ],
    },
    {
        "id": "L4D2C13",
        "title_zh": "刺骨寒溪",
        "title_en": "Cold Stream",
        "chapters": [
            ("c13m1_alpinecreek", "1: 高山溪流", "1: Alpine Creek"),
            ("c13m2_southpinestream", "2: 南松溪流", "2: South Pine Stream"),
            ("c13m3_memorialbridge", "3: 纪念大桥", "3: Memorial Bridge"),
            ("c13m4_cutthroatcreek", "4: 割喉溪流", "4: Cut-throat Creek"),
        ],
        "survival": [
            ("c13m3_memorialbridge", "垃圾场", "Junkyard"),
            ("c13m4_cutthroatcreek", "水厂", "Waterworks"),
        ],
        "scavenge": [],
    },
    {
        "id": "L4D2C14",
        "title_zh": "最后一搏",
        "title_en": "The Last Stand",
        "chapters": [
            ("c14m1_junkyard", "1: 废车场", "1: The Junkyard"),
            ("c14m2_lighthouse", "2: 灯塔终局", "2: Lighthouse Finale"),
        ],
        "survival": [
            ("c14m1_junkyard", "废车场", "Junkyard"),
            ("c14m2_lighthouse", "灯塔", "Lighthouse"),
        ],
        "scavenge": [
            ("c14m1_junkyard", "废车场", "Junkyard"),
            ("c14m2_lighthouse", "灯塔", "Lighthouse"),
        ],
    },
]

_OFFICIAL_CAMPAIGN_BY_ID: Dict[str, dict] = {
    c["id"].lower(): c for c in OFFICIAL_CAMPAIGNS
}
_OFFICIAL_MAP_LOOKUP: Dict[str, dict] = {}
for _camp in OFFICIAL_CAMPAIGNS:
    for _idx, (_mcode, _czh, _cen) in enumerate(_camp["chapters"], start=1):
        _OFFICIAL_MAP_LOOKUP[_mcode.lower()] = {
            "code": _mcode,
            "mission_id": _camp["id"],
            "campaign_zh": _camp["title_zh"],
            "campaign_en": _camp["title_en"],
            "chapter_zh": _czh,
            "chapter_en": _cen,
            "chapter_index": _idx,
            "builtin": True,
        }


def clear_map_caches() -> None:
    with _CACHE_LOCK:
        _VPK_METADATA_CACHE.clear()
        _PHRASES_CACHE.clear()


def resolve_base_gamemode(gamemode: str) -> str:
    """将 L4D2 具体模式（如 realism、teamversus、mutation12）映射为基础章节模式族"""
    gm = (gamemode or 'coop').strip().lower()
    if gm in {'coop', 'realism'}:
        return 'coop'
    if gm in {
        'versus', 'teamversus', 'mutation11', 'mutation12',
        'mutation18', 'mutation19', 'community3', 'community6',
    }:
        return 'versus'
    if gm in {'survival', 'mutation15', 'mutation16'}:
        return 'survival'
    if gm in {'scavenge', 'teamscavenge', 'mutation13'}:
        return 'scavenge'
    return 'coop'


def _has_cjk(text: str) -> bool:
    return bool(text and _CJK_RE.search(text))


def decode_vdf_bytes(raw: bytes) -> str:
    """兼容 UTF-8 / UTF-8-BOM / UTF-16LE / UTF-16BE / GB18030 的 Valve 文本解码器"""
    if not raw:
        return ''
    if raw.startswith(b'\xff\xfe'):
        return raw[2:].decode('utf-16-le', errors='replace')
    if raw.startswith(b'\xfe\xff'):
        return raw[2:].decode('utf-16-be', errors='replace')
    if raw.startswith(b'\xef\xbb\xbf'):
        return raw[3:].decode('utf-8', errors='replace')

    # 无 BOM 的 UTF-16LE 检测（常见于部分自定义 resource 文本）
    sample = raw[:128]
    if len(sample) >= 8 and sample[1::2].count(0) > len(sample) // 4:
        try:
            return raw.decode('utf-16-le')
        except UnicodeDecodeError:
            pass

    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        pass

    try:
        return raw.decode('gb18030')
    except UnicodeDecodeError:
        return raw.decode('utf-8', errors='replace')


def tokenize_vdf(text: str) -> List[Tuple[str, str]]:
    """
    词法切分 Valve KeyValues (VDF) 文本。
    返回 [(token_type, value), ...]，其中 token_type 为 'LBRACE' | 'RBRACE' | 'COND' | 'STR'。
    """
    tokens: List[Tuple[str, str]] = []
    n = len(text)
    i = 0

    while i < n:
        ch = text[i]
        if ch in ' \t\r\n\x00':
            i += 1
            continue

        # 注释处理：// 单行注释 或 /* 块注释 */
        if ch == '/' and i + 1 < n:
            nxt = text[i + 1]
            if nxt == '/':
                nl = text.find('\n', i + 2)
                i = n if nl == -1 else nl + 1
                continue
            if nxt == '*':
                end_blk = text.find('*/', i + 2)
                i = n if end_blk == -1 else end_blk + 2
                continue

        if ch == '{':
            tokens.append(('LBRACE', '{'))
            i += 1
            continue

        if ch == '}':
            tokens.append(('RBRACE', '}'))
            i += 1
            continue

        # 平台条件修饰符，例如 [$X360] 或 [!$X360]
        if ch == '[':
            end_br = text.find(']', i + 1)
            if end_br != -1 and '\n' not in text[i:end_br]:
                tokens.append(('COND', text[i:end_br + 1]))
                i = end_br + 1
                continue

        # 引号字符串
        if ch == '"':
            i += 1
            buf = []
            while i < n:
                c = text[i]
                if c == '\\' and i + 1 < n:
                    nxt_c = text[i + 1]
                    if nxt_c == '\\':
                        buf.append('\\')
                        i += 2
                        continue
                    if nxt_c == '"':
                        nl_pos = text.find('\n', i + 2)
                        tail = (text[i + 2:] if nl_pos == -1 else text[i + 2:nl_pos]).strip()
                        if tail and not tail.startswith('//') and '"' in tail:
                            buf.append('"')
                            i += 2
                            continue
                if c == '"':
                    i += 1
                    break
                buf.append(c)
                i += 1
            tokens.append(('STR', ''.join(buf)))
            continue

        # 非引号裸词（常见于 addoninfo.txt 或部分手写 missions/*.txt）
        start = i
        while i < n and text[i] not in ' \t\r\n{}"\x00':
            if text[i] == '/' and i + 1 < n and text[i + 1] in {'/', '*'}:
                break
            i += 1
        word = text[start:i]
        if word:
            tokens.append(('STR', word))

    return tokens


def _eval_vdf_condition(cond_token: str) -> bool:
    """判断 KeyValues 条件标签在 Linux/PC Dedicated Server 下是否生效"""
    inner = cond_token.strip('[]').strip().upper()
    if not inner:
        return True
    if '$X360' in inner and '!$X360' not in inner:
        return False
    if '$PS3' in inner and '!$PS3' not in inner:
        return False
    return True


class KVNode:
    """大小写不敏感、保留子项顺序的轻量级 Source KeyValues 节点"""
    __slots__ = ('name', 'children')

    def __init__(self, name: str = ''):
        self.name = name
        # children 元素为 (key: str, value: str | KVNode)
        self.children: List[Tuple[str, object]] = []

    def add(self, key: str, value: object) -> None:
        self.children.append((key, value))

    def find_subkey(self, path: str) -> Optional['KVNode']:
        cur: Optional[KVNode] = self
        for seg in path.split('/'):
            if not seg or cur is None:
                continue
            seg_low = seg.lower()
            found = None
            for k, v in cur.children:
                if isinstance(v, KVNode) and k.lower() == seg_low:
                    found = v
                    break
            cur = found
        return cur

    def get_str(self, key: str, default: str = '') -> str:
        key_low = key.lower()
        for k, v in self.children:
            if isinstance(v, str) and k.lower() == key_low:
                return v
        return default

    def get_int(self, key: str, default: int = 0) -> int:
        raw = self.get_str(key, '')
        if not raw:
            return default
        try:
            return int(raw.strip())
        except ValueError:
            return default

    def iter_subkeys(self) -> List[Tuple[str, 'KVNode']]:
        return [(k, v) for k, v in self.children if isinstance(v, KVNode)]

    def iter_values(self) -> List[Tuple[str, str]]:
        return [(k, v) for k, v in self.children if isinstance(v, str)]


def parse_vdf(text: str) -> KVNode:
    """将 VDF 文本解析为 KVNode 树，容忍三方图常见语法瑕疵"""
    tokens = tokenize_vdf(text)
    root = KVNode('__root__')
    n = len(tokens)
    idx = 0

    def parse_block(parent: KVNode) -> None:
        nonlocal idx
        while idx < n:
            tok_type, tok_val = tokens[idx]
            if tok_type == 'RBRACE':
                idx += 1
                return
            if tok_type in {'LBRACE', 'COND'}:
                idx += 1
                continue

            # tok_type == 'STR' -> key
            key = tok_val
            idx += 1
            if idx >= n:
                break

            # key 后可能紧跟条件标签再接 '{'
            cond_ok = True
            if tokens[idx][0] == 'COND':
                cond_ok = _eval_vdf_condition(tokens[idx][1])
                idx += 1
                if idx >= n:
                    break

            nxt_type, nxt_val = tokens[idx]
            if nxt_type == 'LBRACE':
                idx += 1
                sub = KVNode(key)
                parse_block(sub)
                if cond_ok:
                    parent.add(key, sub)
            elif nxt_type == 'STR':
                val = nxt_val
                idx += 1
                if idx < n and tokens[idx][0] == 'COND':
                    cond_ok = cond_ok and _eval_vdf_condition(tokens[idx][1])
                    idx += 1
                # 某些三方图写了 "key" "subtitle" { ... }，向后兼容跳过异常前缀
                if idx < n and tokens[idx][0] == 'LBRACE':
                    idx += 1
                    sub = KVNode(key)
                    parse_block(sub)
                    if cond_ok:
                        parent.add(key, sub)
                elif cond_ok:
                    parent.add(key, val)
            elif nxt_type == 'RBRACE':
                # 缺失 value 的孤立 key，安全回退结束当前块
                idx += 1
                return

    parse_block(root)
    return root


def _read_cstr_from_buf(buf: bytes, pos: int) -> Tuple[str, int]:
    end = buf.find(b'\x00', pos)
    if end == -1:
        return buf[pos:].decode('utf-8', errors='replace'), len(buf)
    return buf[pos:end].decode('utf-8', errors='replace'), end + 1


def _read_vpk_entry_bytes(
    f_main,
    vpk_path: str,
    data_offset: int,
    preload_data: bytes,
    archive_idx: int,
    entry_offset: int,
    entry_len: int,
) -> bytes:
    total_len = len(preload_data) + entry_len
    if total_len > MAX_VPK_TEXT_FILE_BYTES:
        return b''
    if entry_len == 0:
        return preload_data
    if archive_idx == 0x7FFF:
        f_main.seek(data_offset + entry_offset)
        return preload_data + f_main.read(entry_len)

    # 支持多卷 *_dir.vpk（例如 pak01_dir.vpk -> pak01_000.vpk）
    lower_path = vpk_path.lower()
    if lower_path.endswith('_dir.vpk'):
        chunk_path = f"{vpk_path[:-8]}_{archive_idx:03d}.vpk"
        if os.path.isfile(chunk_path):
            try:
                with open(chunk_path, 'rb') as cf:
                    cf.seek(entry_offset)
                    return preload_data + cf.read(entry_len)
            except OSError:
                return preload_data
    return preload_data


def inspect_vpk_file(vpk_path: str) -> Optional[dict]:
    """
    纯 Python 快速读取 VPK v1/v2 目录树及内部地图元数据（missions/*.txt、addoninfo.txt、resource/*、maps/*.bsp）。
    使用 (mtime_ns, size) 进行内存缓存，避免重复解析大体积 VPK。
    """
    try:
        st = os.stat(vpk_path)
    except OSError:
        return None

    sig_key = (st.st_mtime_ns, st.st_size)
    with _CACHE_LOCK:
        cached = _VPK_METADATA_CACHE.get(vpk_path)
        if cached and cached[0] == sig_key:
            return cached[1]

    if st.st_size < 16:
        return None

    bsp_maps: List[str] = []
    mission_texts: List[Tuple[str, str]] = []
    addoninfo_text = ''
    resource_tokens_zh: Dict[str, str] = {}
    resource_tokens_en: Dict[str, str] = {}

    try:
        with open(vpk_path, 'rb') as f:
            hdr12 = f.read(12)
            if len(hdr12) < 12:
                return None
            sig, version, tree_size = struct.unpack('<III', hdr12)
            if sig != VPK_SIGNATURE or version not in (1, 2):
                return None
            if tree_size == 0 or tree_size > MAX_VPK_TREE_BYTES:
                return None

            if version == 1:
                header_size = 12
            else:
                hdr_rest = f.read(16)
                if len(hdr_rest) < 16:
                    return None
                header_size = 28

            tree_buf = f.read(tree_size)
            if len(tree_buf) < tree_size:
                return None

            data_offset = header_size + tree_size
            pos = 0
            tlen = len(tree_buf)
            pending_reads = []

            while pos < tlen:
                ext, pos = _read_cstr_from_buf(tree_buf, pos)
                if not ext:
                    break
                ext_low = ext.strip().lower()

                while pos < tlen:
                    raw_dir, pos = _read_cstr_from_buf(tree_buf, pos)
                    if not raw_dir:
                        break
                    norm_dir = '' if raw_dir == ' ' else raw_dir.replace('\\', '/').strip('/').lower()

                    while pos < tlen:
                        fname, pos = _read_cstr_from_buf(tree_buf, pos)
                        if not fname:
                            break
                        if pos + 18 > tlen:
                            pos = tlen
                            break
                        _, preload_len, archive_idx, entry_offset, entry_len, _ = struct.unpack_from(
                            '<IHHIIH', tree_buf, pos
                        )
                        pos += 18
                        preload_data = tree_buf[pos:pos + preload_len]
                        pos += preload_len

                        if ext_low == 'bsp' and norm_dir == 'maps':
                            clean_fname = fname.strip()
                            if clean_fname and '/' not in clean_fname:
                                bsp_maps.append(clean_fname)
                        elif ext_low == 'txt':
                            fname_low = fname.strip().lower()
                            if norm_dir == 'missions':
                                pending_reads.append(('mission', fname.strip(), preload_data, archive_idx, entry_offset, entry_len))
                            elif norm_dir == '' and fname_low == 'addoninfo':
                                pending_reads.append(('addoninfo', fname.strip(), preload_data, archive_idx, entry_offset, entry_len))
                            elif norm_dir == 'resource' and (
                                'schinese' in fname_low or 'tchinese' in fname_low or 'english' in fname_low
                            ) and 'closecaption' not in fname_low:
                                pending_reads.append(('resource', fname_low, preload_data, archive_idx, entry_offset, entry_len))

            for kind, name_tag, preload_data, archive_idx, entry_offset, entry_len in pending_reads:
                raw_bytes = _read_vpk_entry_bytes(
                    f, vpk_path, data_offset, preload_data, archive_idx, entry_offset, entry_len
                )
                if not raw_bytes:
                    continue
                decoded = decode_vdf_bytes(raw_bytes)
                if kind == 'mission':
                    mission_texts.append((name_tag, decoded))
                elif kind == 'addoninfo' and not addoninfo_text:
                    addoninfo_text = decoded
                elif kind == 'resource':
                    tokens_map = _extract_resource_tokens(decoded)
                    if 'schinese' in name_tag or 'tchinese' in name_tag:
                        resource_tokens_zh.update(tokens_map)
                    else:
                        resource_tokens_en.update(tokens_map)
    except OSError:
        return None

    addon_info = _parse_addon_info(addoninfo_text) if addoninfo_text else {}
    parsed_missions = []
    for m_stem, m_text in mission_texts:
        parsed_missions.extend(_parse_mission_vdf_text(m_text, fallback_name=m_stem))

    result = {
        "vpk_path": vpk_path,
        "vpk_file": os.path.basename(vpk_path),
        "bsp_maps": bsp_maps,
        "addon_info": addon_info,
        "missions": parsed_missions,
        "tokens_zh": resource_tokens_zh,
        "tokens_en": resource_tokens_en,
    }
    with _CACHE_LOCK:
        _VPK_METADATA_CACHE[vpk_path] = (sig_key, result)
    return result


def _extract_resource_tokens(text: str) -> Dict[str, str]:
    """解析 Source 引擎 resource/*_<lang>.txt 中的本地化词条（Tokens 块）"""
    kv = parse_vdf(text)
    tokens_node = kv.find_subkey('lang/Tokens') or kv.find_subkey('Tokens')
    if not tokens_node:
        for _, sub in kv.iter_subkeys():
            t_sub = sub.find_subkey('Tokens')
            if t_sub:
                tokens_node = t_sub
                break
    if not tokens_node:
        return {}
    out: Dict[str, str] = {}
    for k, v in tokens_node.iter_values():
        k_clean = k.lstrip('#').strip().lower()
        if k_clean and v.strip():
            out[k_clean] = v.strip()
    return out


def _parse_addon_info(text: str) -> dict:
    kv = parse_vdf(text)
    node = kv.find_subkey('AddonInfo')
    if not node:
        subs = kv.iter_subkeys()
        node = subs[0][1] if subs else kv
    return {
        "title": node.get_str('addontitle', '').strip(),
        "author": node.get_str('addonauthor', '').strip(),
        "version": node.get_str('addonversion', '').strip(),
        "tagline": node.get_str('addontagline', '').strip(),
    }


def _chapter_sort_key(item: Tuple[str, KVNode]) -> Tuple[int, int, str]:
    raw_k = item[0].strip()
    if raw_k.isdigit():
        return (0, int(raw_k), raw_k)
    return (1, 0, raw_k)


def _parse_single_mission_node(node: KVNode, key_name: str = '', fallback_name: str = '') -> Optional[dict]:
    mission_id = (node.get_str('Name') or key_name or fallback_name).strip()
    if not mission_id:
        return None
    if mission_id.lower() in EXCLUDED_MISSIONS:
        return None

    modes_node = node.find_subkey('modes')
    if not modes_node:
        return None

    builtin = bool(node.get_int('builtin', 0))
    display_title = node.get_str('DisplayTitle', '').strip()
    if display_title == 'N/A':
        display_title = ''

    modes_dict: Dict[str, List[dict]] = {}
    for mode_name, mode_sub in modes_node.iter_subkeys():
        m_key = mode_name.strip().lower()
        if not m_key:
            continue
        chapters = []
        seen_maps = set()
        sorted_subs = sorted(mode_sub.iter_subkeys(), key=_chapter_sort_key)
        for ch_idx, (ch_key, ch_node) in enumerate(sorted_subs, start=1):
            map_code = ch_node.get_str('Map', '').strip()
            if not map_code or map_code == 'N/A' or '/' in map_code or '\\' in map_code:
                continue
            map_low = map_code.lower()
            if map_low in seen_maps:
                continue
            seen_maps.add(map_low)
            disp_name = ch_node.get_str('DisplayName', '').strip()
            if disp_name == 'N/A':
                disp_name = ''
            chapters.append({
                "order": int(ch_key) if ch_key.strip().isdigit() else ch_idx,
                "code": map_code,
                "display_name": disp_name,
            })
        if chapters:
            modes_dict[m_key] = chapters

    if not modes_dict:
        return None

    return {
        "id": mission_id,
        "builtin": builtin,
        "display_title": display_title,
        "modes": modes_dict,
    }


def _parse_mission_vdf_text(text: str, fallback_name: str = '') -> List[dict]:
    """解析单个 missions/*.txt 或导出的 Missions 集合文件"""
    kv = parse_vdf(text)
    results = []
    for top_key, sub in kv.iter_subkeys():
        low = top_key.strip().lower()
        if low == 'mission':
            parsed = _parse_single_mission_node(sub, fallback_name=fallback_name)
            if parsed:
                results.append(parsed)
        elif low == 'missions':
            for m_key, m_sub in sub.iter_subkeys():
                parsed = _parse_single_mission_node(m_sub, key_name=m_key, fallback_name=m_key)
                if parsed:
                    results.append(parsed)
        else:
            parsed = _parse_single_mission_node(sub, key_name=top_key, fallback_name=fallback_name)
            if parsed:
                results.append(parsed)
    return results


def _load_phrases_file(file_path: str) -> Dict[str, Dict[str, str]]:
    """读取 SourceMod translations/*.phrases.txt 并缓存结果"""
    try:
        st = os.stat(file_path)
    except OSError:
        return {}

    sig_key = (st.st_mtime_ns, st.st_size)
    with _CACHE_LOCK:
        cached = _PHRASES_CACHE.get(file_path)
        if cached and cached[0] == sig_key:
            return cached[1]

    try:
        with open(file_path, 'rb') as f:
            raw = f.read(MAX_VPK_TEXT_FILE_BYTES * 2)
    except OSError:
        return {}

    kv = parse_vdf(decode_vdf_bytes(raw))
    phrases_node = kv.find_subkey('Phrases')
    if not phrases_node:
        subs = kv.iter_subkeys()
        phrases_node = subs[0][1] if subs else kv

    out: Dict[str, Dict[str, str]] = {}
    for phrase_key, p_sub in phrases_node.iter_subkeys():
        norm_key = phrase_key.strip().lower()
        if not norm_key:
            continue
        langs = {}
        for lang_k, lang_v in p_sub.iter_values():
            lk = lang_k.strip().lower()
            lv = lang_v.strip()
            if lk and lv:
                langs[lk] = lv
        if langs:
            out[norm_key] = langs

    with _CACHE_LOCK:
        _PHRASES_CACHE[file_path] = (sig_key, out)
    return out


def _collect_phrase_dictionaries(server_root: str, app_base_dir: str = '') -> Tuple[Dict[str, Dict[str, str]], Dict[str, Dict[str, str]]]:
    """
    汇总 l4d2_map_vote 插件的 missions.phrases.txt 与 chapters.phrases.txt 翻译表。
    同时检索 Available_Plugins（未安装时）与 SERVER_ROOT/left4dead2（已安装/动态导出后）。
    """
    mission_phrases: Dict[str, Dict[str, str]] = {}
    chapter_phrases: Dict[str, Dict[str, str]] = {}

    trans_roots = []
    if app_base_dir:
        avail_dir = os.path.join(app_base_dir, 'Available_Plugins')
        if os.path.isdir(avail_dir):
            try:
                for entry in sorted(os.listdir(avail_dir)):
                    cand = os.path.join(avail_dir, entry, 'left4dead2', 'addons', 'sourcemod', 'translations')
                    if os.path.isdir(cand):
                        trans_roots.append(cand)
            except OSError:
                pass

    if server_root:
        srv_trans = os.path.join(server_root, 'left4dead2', 'addons', 'sourcemod', 'translations')
        if os.path.isdir(srv_trans):
            trans_roots.append(srv_trans)

    rel_candidates_missions = [
        'missions.phrases.txt',
        'chi/missions.phrases.txt',
        'zho/missions.phrases.txt',
    ]
    rel_candidates_chapters = [
        'chapters.phrases.txt',
        'chi/chapters.phrases.txt',
        'zho/chapters.phrases.txt',
    ]

    for root in trans_roots:
        for rel in rel_candidates_missions:
            fp = os.path.join(root, rel)
            if os.path.isfile(fp):
                for k, langs in _load_phrases_file(fp).items():
                    mission_phrases.setdefault(k, {}).update(langs)

        for rel in rel_candidates_chapters:
            fp = os.path.join(root, rel)
            if os.path.isfile(fp):
                for k, langs in _load_phrases_file(fp).items():
                    chapter_phrases.setdefault(k, {}).update(langs)

    return mission_phrases, chapter_phrases


def _resolve_token_text(raw_val: str, tokens_zh: Dict[str, str], tokens_en: Dict[str, str]) -> Tuple[str, str]:
    if not raw_val:
        return '', ''
    if raw_val.startswith('#'):
        tk = raw_val[1:].strip().lower()
        return tokens_zh.get(tk, ''), tokens_en.get(tk, '')
    return raw_val, raw_val


def _clean_vpk_stem(vpk_file: str) -> str:
    stem = os.path.splitext(os.path.basename(vpk_file))[0]
    return re.sub(r'[_]+', ' ', stem).strip()


def _resolve_third_party_campaign_titles(
    mission_id: str,
    display_title: str,
    addon_title: str,
    vpk_file: str,
    mission_phrases: Dict[str, Dict[str, str]],
    tokens_zh: Dict[str, str],
    tokens_en: Dict[str, str],
) -> Tuple[str, str]:
    """参照 l4d2_map_vote 翻译优先级并结合 addoninfo.txt 与 VPK 文件名解析三方图中文/英文名称"""
    m_low = mission_id.lower()
    p_entry = mission_phrases.get(m_low, {})
    phrase_zh = p_entry.get('chi') or p_entry.get('zho') or ''
    phrase_en = p_entry.get('en') or ''

    tok_zh, tok_en = _resolve_token_text(display_title, tokens_zh, tokens_en)
    clean_addon = addon_title.strip() if addon_title and addon_title.strip().lower() not in {'n/a', 'addon'} else ''
    vpk_stem = _clean_vpk_stem(vpk_file) if vpk_file else ''

    # 避免把原样导出的内部 mission_id 当作有效翻译覆盖掉更有意义的 addon_title
    meaningful_phrase_zh = phrase_zh if phrase_zh and phrase_zh.lower() != m_low else ''
    meaningful_phrase_en = phrase_en if phrase_en and phrase_en.lower() != m_low else ''
    meaningful_disp_zh = tok_zh if tok_zh and tok_zh.lower() != m_low else ''
    meaningful_disp_en = tok_en if tok_en and tok_en.lower() != m_low else ''

    # 1. 解析英文标题
    title_en = (
        meaningful_phrase_en
        or meaningful_disp_en
        or clean_addon
        or tok_en
        or phrase_en
        or vpk_stem
        or mission_id
    )

    # 2. 解析中文标题（优先取含中文的翻译 / DisplayTitle / addoninfo.txt / VPK 文件名）
    if meaningful_phrase_zh and _has_cjk(meaningful_phrase_zh):
        title_zh = meaningful_phrase_zh
    elif meaningful_disp_zh and _has_cjk(meaningful_disp_zh):
        title_zh = meaningful_disp_zh
    elif clean_addon and _has_cjk(clean_addon):
        title_zh = clean_addon
    elif vpk_stem and _has_cjk(vpk_stem):
        base_en = meaningful_disp_en or meaningful_phrase_en
        title_zh = f"{vpk_stem} ({base_en})" if base_en and base_en.lower() not in vpk_stem.lower() else vpk_stem
    else:
        title_zh = (
            meaningful_phrase_zh
            or meaningful_disp_zh
            or clean_addon
            or tok_zh
            or phrase_zh
            or vpk_stem
            or mission_id
        )

    return title_zh, title_en


def _resolve_chapter_titles(
    map_code: str,
    chapter_index: int,
    raw_display_name: str,
    chapter_phrases: Dict[str, Dict[str, str]],
    tokens_zh: Dict[str, str],
    tokens_en: Dict[str, str],
) -> Tuple[str, str]:
    code_low = map_code.lower()
    if code_low in _OFFICIAL_MAP_LOOKUP:
        off = _OFFICIAL_MAP_LOOKUP[code_low]
        return off["chapter_zh"], off["chapter_en"]

    p_entry = chapter_phrases.get(code_low, {})
    phrase_zh = p_entry.get('chi') or p_entry.get('zho') or ''
    phrase_en = p_entry.get('en') or ''
    tok_zh, tok_en = _resolve_token_text(raw_display_name, tokens_zh, tokens_en)

    meaningful_p_zh = phrase_zh if phrase_zh and phrase_zh.lower() != code_low else ''
    meaningful_p_en = phrase_en if phrase_en and phrase_en.lower() != code_low else ''
    meaningful_t_zh = tok_zh if tok_zh and tok_zh.lower() != code_low else ''
    meaningful_t_en = tok_en if tok_en and tok_en.lower() != code_low else ''

    title_en = meaningful_p_en or meaningful_t_en or phrase_en or tok_en or f"{chapter_index}: {map_code}"
    if meaningful_p_zh and _has_cjk(meaningful_p_zh):
        title_zh = meaningful_p_zh
    elif meaningful_t_zh and _has_cjk(meaningful_t_zh):
        title_zh = meaningful_t_zh
    else:
        title_zh = meaningful_p_zh or meaningful_t_zh or phrase_zh or tok_zh or f"第 {chapter_index} 章: {map_code}"

    return title_zh, title_en


def _build_official_campaign_records() -> List[dict]:
    records = []
    for camp in OFFICIAL_CAMPAIGNS:
        coop_list = [
            {
                "index": idx,
                "code": code,
                "title_zh": czh,
                "title_en": cen,
                "is_finale": len(camp["chapters"]) > 1 and idx == len(camp["chapters"]),
            }
            for idx, (code, czh, cen) in enumerate(camp["chapters"], start=1)
        ]
        modes_map: Dict[str, List[dict]] = {
            "coop": coop_list,
            "versus": [dict(ch) for ch in coop_list],
        }
        if camp.get("survival"):
            modes_map["survival"] = [
                {
                    "index": idx,
                    "code": code,
                    "title_zh": czh,
                    "title_en": cen,
                    "is_finale": False,
                }
                for idx, (code, czh, cen) in enumerate(camp["survival"], start=1)
            ]
        if camp.get("scavenge"):
            modes_map["scavenge"] = [
                {
                    "index": idx,
                    "code": code,
                    "title_zh": czh,
                    "title_en": cen,
                    "is_finale": False,
                }
                for idx, (code, czh, cen) in enumerate(camp["scavenge"], start=1)
            ]

        records.append({
            "id": camp["id"],
            "builtin": True,
            "official": True,
            "title_zh": camp["title_zh"],
            "title_en": camp["title_en"],
            "vpk_file": "",
            "author": "Valve",
            "modes_map": modes_map,
        })
    return records


def _discover_addon_vpk_paths(server_root: str) -> List[str]:
    """扫描 left4dead2/addons 及其子目录（如 workshop）中的所有三方 .vpk 文件"""
    addons_dir = os.path.join(server_root, 'left4dead2', 'addons')
    if not os.path.isdir(addons_dir):
        return []

    skip_dirs = {'sourcemod', 'metamod', 'stripper', 'tickrate_enabler'}
    vpk_paths: List[str] = []
    try:
        for cur_root, dirs, files in os.walk(addons_dir):
            dirs[:] = sorted(d for d in dirs if d.lower() not in skip_dirs and not d.startswith('.'))
            for fn in sorted(files):
                if not fn.lower().endswith('.vpk'):
                    continue
                # 跳过多卷数据分卷（如 xxx_000.vpk），仅当存在对应 _dir.vpk 时由 _dir.vpk 读取
                if re.search(r'_\d{3}\.vpk$', fn, re.IGNORECASE):
                    prefix_dir = re.sub(r'_\d{3}\.vpk$', '_dir.vpk', fn, flags=re.IGNORECASE)
                    if os.path.isfile(os.path.join(cur_root, prefix_dir)):
                        continue
                vpk_paths.append(os.path.join(cur_root, fn))
    except OSError:
        return []
    return vpk_paths


def _discover_loose_bsp_maps(server_root: str) -> Dict[str, str]:
    """扫描服务端各游戏目录下的散包 maps/*.bsp，返回 {lower_code: actual_code}"""
    found: Dict[str, str] = {}
    for sub_game in ('left4dead2', 'left4dead2_dlc1', 'left4dead2_dlc2', 'left4dead2_dlc3', 'update'):
        maps_dir = os.path.join(server_root, sub_game, 'maps')
        if not os.path.isdir(maps_dir):
            continue
        try:
            for fn in sorted(os.listdir(maps_dir)):
                if fn.lower().endswith('.bsp') and os.path.isfile(os.path.join(maps_dir, fn)):
                    stem = fn[:-4].strip()
                    if stem:
                        found[stem.lower()] = stem
        except OSError:
            continue
    return found


def _discover_loose_missions(server_root: str) -> List[dict]:
    """扫描 left4dead2/missions/*.txt 中的解包版三方地图任务定义"""
    missions_dir = os.path.join(server_root, 'left4dead2', 'missions')
    if not os.path.isdir(missions_dir):
        return []
    items = []
    try:
        for fn in sorted(os.listdir(missions_dir)):
            if not fn.lower().endswith('.txt'):
                continue
            fp = os.path.join(missions_dir, fn)
            if not os.path.isfile(fp):
                continue
            try:
                with open(fp, 'rb') as f:
                    raw = f.read(MAX_VPK_TEXT_FILE_BYTES)
                stem = os.path.splitext(fn)[0]
                for parsed in _parse_mission_vdf_text(decode_vdf_bytes(raw), fallback_name=stem):
                    if not parsed.get('builtin') and parsed['id'].lower() not in _OFFICIAL_CAMPAIGN_BY_ID:
                        items.append((fn, parsed))
            except OSError:
                continue
    except OSError:
        return []
    return items


def _natural_bsp_sort_key(code: str) -> Tuple:
    parts = re.split(r'(\d+)', code.lower())
    return tuple(int(p) if p.isdigit() else p for p in parts)


def scan_all_campaigns(server_root: str, app_base_dir: str = '') -> Tuple[List[dict], Dict[str, str]]:
    """
    扫描汇总全部官方地图与三方地图战役及章节信息。
    返回 (campaign_records, bsp_case_map)
    """
    official_records = _build_official_campaign_records()
    bsp_case_map: Dict[str, str] = {k: v["code"] for k, v in _OFFICIAL_MAP_LOOKUP.items()}

    if not server_root or not os.path.isdir(server_root):
        return official_records, bsp_case_map

    mission_phrases, chapter_phrases = _collect_phrase_dictionaries(server_root, app_base_dir=app_base_dir)

    # 1. 收集所有有效 bsp 地图（参照 l4d2_map_vote IsMapValidEx，支持跨 part1/part2 VPK 分卷验证）
    loose_bsps = _discover_loose_bsp_maps(server_root)
    bsp_case_map.update(loose_bsps)

    vpk_infos = []
    for vpk_path in _discover_addon_vpk_paths(server_root):
        info = inspect_vpk_file(vpk_path)
        if not info:
            continue
        vpk_infos.append(info)
        for bsp_name in info["bsp_maps"]:
            bsp_case_map.setdefault(bsp_name.lower(), bsp_name)

    # 2. 解析 VPK 与散包中的三方任务定义（合并多卷重复 mission）
    third_party_by_id: Dict[str, dict] = {}
    third_party_order: List[str] = []
    claimed_bsps = set(_OFFICIAL_MAP_LOOKUP.keys())

    def register_third_party_mission(
        m_data: dict,
        vpk_file: str,
        addon_info: dict,
        tokens_zh: Dict[str, str],
        tokens_en: Dict[str, str],
    ) -> None:
        m_id = m_data["id"]
        m_low = m_id.lower()
        if m_low in EXCLUDED_MISSIONS or m_low in _OFFICIAL_CAMPAIGN_BY_ID or m_data.get("builtin"):
            return

        # 校验章节地图有效性并标准化为真实 bsp 大小写
        resolved_modes: Dict[str, List[dict]] = {}
        for mode_code, ch_list in m_data["modes"].items():
            valid_chapters = []
            for ch in ch_list:
                raw_code = ch["code"]
                c_low = raw_code.lower()
                claimed_bsps.add(c_low)
                if c_low not in bsp_case_map:
                    continue
                actual_code = bsp_case_map[c_low]
                idx = len(valid_chapters) + 1
                czh, cen = _resolve_chapter_titles(
                    actual_code, idx, ch.get("display_name", ""),
                    chapter_phrases, tokens_zh, tokens_en,
                )
                valid_chapters.append({
                    "index": idx,
                    "code": actual_code,
                    "title_zh": czh,
                    "title_en": cen,
                    "is_finale": False,
                })
            if len(valid_chapters) > 1 and mode_code in {'coop', 'versus', 'realism', 'teamversus'}:
                valid_chapters[-1]["is_finale"] = True
            if valid_chapters:
                resolved_modes[mode_code] = valid_chapters

        if not resolved_modes:
            return

        t_zh, t_en = _resolve_third_party_campaign_titles(
            mission_id=m_id,
            display_title=m_data.get("display_title", ""),
            addon_title=addon_info.get("title", ""),
            vpk_file=vpk_file,
            mission_phrases=mission_phrases,
            tokens_zh=tokens_zh,
            tokens_en=tokens_en,
        )

        if m_low not in third_party_by_id:
            third_party_order.append(m_low)
            third_party_by_id[m_low] = {
                "id": m_id,
                "builtin": False,
                "official": False,
                "title_zh": t_zh,
                "title_en": t_en,
                "vpk_files": [vpk_file] if vpk_file else [],
                "author": addon_info.get("author", ""),
                "modes_map": resolved_modes,
            }
        else:
            existing = third_party_by_id[m_low]
            if vpk_file and vpk_file not in existing["vpk_files"]:
                existing["vpk_files"].append(vpk_file)
            for mk, mv in resolved_modes.items():
                if mk not in existing["modes_map"] or len(mv) > len(existing["modes_map"][mk]):
                    existing["modes_map"][mk] = mv
            if not _has_cjk(existing["title_zh"]) and _has_cjk(t_zh):
                existing["title_zh"] = t_zh

    for info in vpk_infos:
        for m_data in info["missions"]:
            register_third_party_mission(
                m_data=m_data,
                vpk_file=info["vpk_file"],
                addon_info=info["addon_info"],
                tokens_zh=info["tokens_zh"],
                tokens_en=info["tokens_en"],
            )

    for fn, m_data in _discover_loose_missions(server_root):
        register_third_party_mission(
            m_data=m_data,
            vpk_file=fn,
            addon_info={},
            tokens_zh={},
            tokens_en={},
        )

    # 3. 兜底识别不含 missions/*.txt 但包含独立 maps/*.bsp 的三方 VPK 地图包
    for info in vpk_infos:
        if info["missions"]:
            continue
        unclaimed = [
            b for b in info["bsp_maps"]
            if b.lower() not in claimed_bsps and b.lower() not in EXCLUDED_LOOSE_BSPS
        ]
        if not unclaimed:
            continue
        unclaimed.sort(key=_natural_bsp_sort_key)
        for b in unclaimed:
            claimed_bsps.add(b.lower())

        syn_id = f"vpk::{os.path.splitext(info['vpk_file'])[0]}"
        t_zh, t_en = _resolve_third_party_campaign_titles(
            mission_id=syn_id,
            display_title='',
            addon_title=info["addon_info"].get("title", ""),
            vpk_file=info["vpk_file"],
            mission_phrases=mission_phrases,
            tokens_zh=info["tokens_zh"],
            tokens_en=info["tokens_en"],
        )
        chapters = []
        for idx, bsp_code in enumerate(unclaimed, start=1):
            czh, cen = _resolve_chapter_titles(
                bsp_code, idx, '', chapter_phrases, info["tokens_zh"], info["tokens_en"]
            )
            chapters.append({
                "index": idx,
                "code": bsp_code,
                "title_zh": czh,
                "title_en": cen,
                "is_finale": len(unclaimed) > 1 and idx == len(unclaimed),
            })
        syn_low = syn_id.lower()
        third_party_order.append(syn_low)
        third_party_by_id[syn_low] = {
            "id": syn_id,
            "builtin": False,
            "official": False,
            "title_zh": t_zh,
            "title_en": t_en,
            "vpk_files": [info["vpk_file"]],
            "author": info["addon_info"].get("author", ""),
            "modes_map": {"coop": chapters},
        }

    # 4. 兜底识别直接上传至 left4dead2/maps/*.bsp 的独立散包地图
    orphan_loose = [
        actual for low, actual in loose_bsps.items()
        if low not in claimed_bsps and low not in EXCLUDED_LOOSE_BSPS
    ]
    if orphan_loose:
        orphan_loose.sort(key=_natural_bsp_sort_key)
        chapters = []
        for idx, bsp_code in enumerate(orphan_loose, start=1):
            czh, cen = _resolve_chapter_titles(bsp_code, idx, '', chapter_phrases, {}, {})
            chapters.append({
                "index": idx,
                "code": bsp_code,
                "title_zh": czh,
                "title_en": cen,
                "is_finale": False,
            })
        syn_low = 'loose::custom_maps'
        third_party_order.append(syn_low)
        third_party_by_id[syn_low] = {
            "id": "LooseCustomMaps",
            "builtin": False,
            "official": False,
            "title_zh": "独立散包地图 (maps/*.bsp)",
            "title_en": "Standalone BSP Maps",
            "vpk_files": [],
            "author": "",
            "modes_map": {"coop": chapters},
        }

    third_party_records = []
    for key_low in third_party_order:
        rec = third_party_by_id[key_low]
        third_party_records.append({
            "id": rec["id"],
            "builtin": False,
            "official": False,
            "title_zh": rec["title_zh"],
            "title_en": rec["title_en"],
            "vpk_file": ", ".join(rec["vpk_files"]),
            "author": rec["author"],
            "modes_map": rec["modes_map"],
        })

    return official_records + third_party_records, bsp_case_map


def _select_chapters_for_mode(modes_map: Dict[str, List[dict]], gamemode: str) -> Tuple[List[dict], str, bool]:
    gm = (gamemode or 'coop').strip().lower()
    base_gm = resolve_base_gamemode(gm)

    if gm in modes_map and modes_map[gm]:
        return modes_map[gm], gm, True
    if base_gm in modes_map and modes_map[base_gm]:
        return modes_map[base_gm], base_gm, True

    for fallback in ('coop', 'versus', 'survival', 'scavenge'):
        if fallback in modes_map and modes_map[fallback]:
            return modes_map[fallback], fallback, False

    first_mode = next(iter(modes_map.keys()))
    return modes_map[first_mode], first_mode, False


def get_campaigns_for_gamemode(server_root: str, gamemode: str = 'coop', app_base_dir: str = '') -> dict:
    """按实例当前游戏模式生成前端可直接渲染的官方 + 三方战役及具体章节树"""
    gm = (gamemode or 'coop').strip().lower()
    base_gm = resolve_base_gamemode(gm)
    records, bsp_case_map = scan_all_campaigns(server_root, app_base_dir=app_base_dir)

    campaigns = []
    official_count = 0
    third_party_count = 0

    for rec in records:
        modes_map = rec["modes_map"]
        # 官方战役在生存/清道夫模式下若无对应官方竞技场（如刺骨寒溪无清道夫），回退保留完整战役章节并标记 mode_matched=False
        chapters, mode_used, mode_matched = _select_chapters_for_mode(modes_map, gm)
        all_coop_chapters = modes_map.get("coop") or chapters

        if rec["builtin"]:
            official_count += 1
        else:
            third_party_count += 1

        campaigns.append({
            "id": rec["id"],
            "builtin": rec["builtin"],
            "official": rec["official"],
            "title_zh": rec["title_zh"],
            "title_en": rec["title_en"],
            "vpk_file": rec.get("vpk_file", ""),
            "author": rec.get("author", ""),
            "modes": list(modes_map.keys()),
            "mode_used": mode_used,
            "mode_matched": mode_matched,
            "chapter_count": len(chapters),
            "chapters": chapters,
            "all_chapters": all_coop_chapters if all_coop_chapters is not chapters else chapters,
        })

    return {
        "gamemode": gm,
        "base_mode": base_gm,
        "campaigns": campaigns,
        "bsp_case_map": bsp_case_map,
        "counts": {
            "official": official_count,
            "third_party": third_party_count,
            "total": official_count + third_party_count,
        },
    }


def lookup_map_info(map_code: str, server_root: str = '', app_base_dir: str = '') -> dict:
    """根据地图代码反查所属战役（官方或三方）及章节名称"""
    raw = (map_code or '').strip()
    if not raw:
        return {
            "code": "",
            "mission_id": "",
            "campaign_zh": "",
            "campaign_en": "",
            "chapter_zh": "",
            "chapter_en": "",
            "builtin": True,
            "known": False,
        }

    low = raw.lower()
    if low in _OFFICIAL_MAP_LOOKUP:
        info = _OFFICIAL_MAP_LOOKUP[low]
        return {**info, "known": True}

    records, _ = scan_all_campaigns(server_root, app_base_dir=app_base_dir)
    for rec in records:
        if rec["builtin"]:
            continue
        for ch_list in rec["modes_map"].values():
            for ch in ch_list:
                if ch["code"].lower() == low:
                    return {
                        "code": ch["code"],
                        "mission_id": rec["id"],
                        "campaign_zh": rec["title_zh"],
                        "campaign_en": rec["title_en"],
                        "chapter_zh": ch["title_zh"],
                        "chapter_en": ch["title_en"],
                        "chapter_index": ch["index"],
                        "builtin": False,
                        "vpk_file": rec.get("vpk_file", ""),
                        "known": True,
                    }

    return {
        "code": raw,
        "mission_id": "",
        "campaign_zh": "",
        "campaign_en": "",
        "chapter_zh": "",
        "chapter_en": "",
        "builtin": False,
        "known": False,
    }


def build_legacy_flat_maps(campaigns: List[dict]) -> List[dict]:
    """生成向后兼容的扁平 maps 列表（包含所有官方与三方图章节）"""
    flat = []
    seen = set()
    for camp in campaigns:
        c_label = (
            f"{camp['title_zh']} ({camp['title_en']})"
            if camp['title_en'] and camp['title_en'].lower() != camp['title_zh'].lower()
            else camp['title_zh']
        )
        for ch in camp.get("chapters", []):
            code_low = ch["code"].lower()
            if code_low in seen:
                continue
            seen.add(code_low)
            flat.append({
                "code": ch["code"],
                "campaign": c_label,
                "campaign_zh": camp["title_zh"],
                "campaign_en": camp["title_en"],
                "chapter": ch["title_zh"],
                "chapter_zh": ch["title_zh"],
                "chapter_en": ch["title_en"],
                "builtin": camp["builtin"],
                "mission_id": camp["id"],
                "mode": camp.get("mode_used", "coop"),
            })
    return flat
