import ctypes
import ctypes.util
import pathlib
import struct

UI_TEXT_CORPUS = """
 !\"#$%&'()*+,-./0123456789:;<=>?@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_`abcdefghijklmnopqrstuvwxyz{|}~
·—：，。、/|【】（）+-#%°《》「」
捏脸智能返回导入随机导出模型保存基因万相集分享预设镜头光影纯净重置全屏隐藏继续确定取消
左侧全部右侧对称镜像左右微调单侧双侧
三庭五眼中轴线标准比例上庭中庭下庭内眼角间距外眼角脸宽控制点拖拽旋转推拉缩放平移
脸型眉眼鼻部嘴唇耳朵肤质妆容发型神态骨相皮相移动细节瑕疵预览场景天气时间
面部轮廓与比例五官细节微调多场景预览
清冷剑仙温婉闺秀少年侠客异域舞姬世家公子英气女侠空谷幽兰塞北刀客东方侠女无双公子
鹅蛋脸瓜子脸圆润幼态清瘦骨感方正英气菱形高级
丹凤眼桃花眼杏仁圆眼柳叶细眼瑞凤微挑清冷垂眼
悬胆琼鼻小巧翘鼻挺拔剑鼻温润水滴古典直鼻娇俏盒鼻
樱桃小口花瓣唇饱满欲滴微笑唇角清冷薄唇古典嘟唇
圆润福耳精灵尖耳小巧贴耳秀气招风古典长耳娇俏垂珠
凝脂冷白羊脂暖玉象牙柔肤清透小麦蜜色健康瓷白无瑕
桃夭春色清透伪素烟熏侠影朱砂宫妆冷月微醺梨园戏韵
流金桂冠云鬓侧编高马尾侠披肩青丝绾发仙髻碎发少年空气刘海龙须刘海
清冷平静浅笑嫣然凝眸远眺微嗔灵动英气凛然垂眸沉思
中庭长度额头宽度颧骨轮廓颧弓高低颧骨外扩下颌线条下颌宽度下颌折角下巴长度下巴尖度下巴翘度太阳穴宽脸颊饱满苹果肌面部纵深颅顶高度颈部粗细头部整体
眉形粗细眉头高低眉中挑度眉峰角度眉尾聚散眉尾高低眼型大小眼睛整体眼球整体眼位高低上下间距左右间距眼距宽窄眼尾上挑内眦开合上眼皮头上眼皮尾下眼皮卧蚕厚度瞳孔大小虹膜色相眼神高光睫毛浓密
鼻梁高度山根高低山根宽窄鼻背宽窄鼻背弧度鼻头大小鼻尖翘度鼻尖精致鼻翼宽度鼻翼厚薄鼻孔显露鼻底高低
嘴唇厚度上唇厚度下唇厚度嘴唇位置嘴裂宽度嘴角高低嘴角笑意唇峰锐度唇珠饱满人中深浅唇部前突
耳朵大小耳廓外展耳尖长度耳垂饱满耳位高低耳廓前后
肤色冷暖肤色明度水光凝脂毛孔细腻泪痣美人泪痣位置雀斑点缀法令微纹面部疤痕疤痕深浅肌肤红润黑眼圈血色感
眼影浓度眼影色相眼影晕染眼线勾勒睫毛纤长腮红晕染腮红位置唇釉水光唇彩浓淡唇彩红润花钿点绛修容立体高光水润
发色明度发色冷暖挑染渐变刘海轻盈发量蓬松丝绸光泽发冠流金耳坠晶莹云肩礼服
微笑弧度眨眼闭合挑眉神采张口幅度视线左右视线上下歪头神韵抿嘴微表情
星河万相红墙回廊碧瓦丹墀玄影暗室
个人主页局内实机拍照模式放大镜头
晴天晨曦正午暮色星夜微风细雨雾霭流光
上传照片剪贴板粘贴重建成功已保存顶点面片格式文件就绪正在处理自由视角退出切换检查
"""


class CGPoint(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]


class CGSize(ctypes.Structure):
    _fields_ = [("width", ctypes.c_double), ("height", ctypes.c_double)]


class CGPathElement(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int32), ("points", ctypes.POINTER(CGPoint))]


CGPathApplierFunction = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.POINTER(CGPathElement))


def load_coretext():
    cf = ctypes.CDLL(ctypes.util.find_library("CoreFoundation"))
    cg = ctypes.CDLL(ctypes.util.find_library("CoreGraphics"))
    ct = ctypes.CDLL(ctypes.util.find_library("CoreText"))

    cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
    cf.CFStringCreateWithCString.restype = ctypes.c_void_p
    cf.CFRelease.argtypes = [ctypes.c_void_p]
    cf.CFRelease.restype = None

    ct.CTFontCreateWithName.argtypes = [ctypes.c_void_p, ctypes.c_double, ctypes.c_void_p]
    ct.CTFontCreateWithName.restype = ctypes.c_void_p
    ct.CTFontGetGlyphsForCharacters.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_uint16),
        ctypes.POINTER(ctypes.c_uint16),
        ctypes.c_long,
    ]
    ct.CTFontGetGlyphsForCharacters.restype = ctypes.c_bool
    ct.CTFontGetAdvancesForGlyphs.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_uint16),
        ctypes.POINTER(CGSize),
        ctypes.c_long,
    ]
    ct.CTFontGetAdvancesForGlyphs.restype = ctypes.c_double
    ct.CTFontCreatePathForGlyph.argtypes = [ctypes.c_void_p, ctypes.c_uint16, ctypes.c_void_p]
    ct.CTFontCreatePathForGlyph.restype = ctypes.c_void_p

    cg.CGPathApply.argtypes = [ctypes.c_void_p, ctypes.c_void_p, CGPathApplierFunction]
    cg.CGPathApply.restype = None
    cg.CGPathRelease.argtypes = [ctypes.c_void_p]
    cg.CGPathRelease.restype = None
    return cf, cg, ct


def cubic_to_quadratics(p0, c1, c2, p3):
    m01 = ((p0[0] + c1[0]) * 0.5, (p0[1] + c1[1]) * 0.5)
    m12 = ((c1[0] + c2[0]) * 0.5, (c1[1] + c2[1]) * 0.5)
    m23 = ((c2[0] + p3[0]) * 0.5, (c2[1] + p3[1]) * 0.5)
    m012 = ((m01[0] + m12[0]) * 0.5, (m01[1] + m12[1]) * 0.5)
    m123 = ((m12[0] + m23[0]) * 0.5, (m12[1] + m23[1]) * 0.5)
    mid = ((m012[0] + m123[0]) * 0.5, (m012[1] + m123[1]) * 0.5)

    q1 = (p0[0] + 0.75 * (m01[0] - p0[0]) + 0.25 * (m012[0] - m01[0]),
          p0[1] + 0.75 * (m01[1] - p0[1]) + 0.25 * (m012[1] - m01[1]))
    q2 = (mid[0] + 0.75 * (m123[0] - mid[0]) + 0.25 * (m23[0] - m123[0]),
          mid[1] + 0.75 * (m123[1] - mid[1]) + 0.25 * (m23[1] - m123[1]))
    return [(q1[0], q1[1], False), (mid[0], mid[1], True), (q2[0], q2[1], False), (p3[0], p3[1], True)]


def extract_glyph_contours(cf, cg, ct, fonts, cp):
    uch = ctypes.c_uint16(cp)
    gid = ctypes.c_uint16(0)
    chosen_font = None
    for f in fonts:
        if ct.CTFontGetGlyphsForCharacters(f, ctypes.byref(uch), ctypes.byref(gid), 1) and gid.value != 0:
            chosen_font = f
            break
    if chosen_font is None:
        return 500, []

    adv = CGSize()
    ct.CTFontGetAdvancesForGlyphs(chosen_font, 0, ctypes.byref(gid), ctypes.byref(adv), 1)
    adv_w = max(220, min(1200, int(round(adv.width))))

    path = ct.CTFontCreatePathForGlyph(chosen_font, gid, None)
    if not path:
        return adv_w, []

    contours = []
    cur = []
    pen = [0.0, 0.0]

    @CGPathApplierFunction
    def visit(_info, elem_ptr):
        el = elem_ptr.contents
        t = el.type
        if t == 0:
            if len(cur) >= 3:
                contours.append(list(cur))
            cur.clear()
            x, y = el.points[0].x, el.points[0].y
            cur.append((x, y, True))
            pen[0], pen[1] = x, y
        elif t == 1:
            x, y = el.points[0].x, el.points[0].y
            if abs(x - pen[0]) > 0.25 or abs(y - pen[1]) > 0.25:
                cur.append((x, y, True))
                pen[0], pen[1] = x, y
        elif t == 2:
            cx, cy = el.points[0].x, el.points[0].y
            x, y = el.points[1].x, el.points[1].y
            cur.append((cx, cy, False))
            cur.append((x, y, True))
            pen[0], pen[1] = x, y
        elif t == 3:
            p0 = (pen[0], pen[1])
            c1 = (el.points[0].x, el.points[0].y)
            c2 = (el.points[1].x, el.points[1].y)
            p3 = (el.points[2].x, el.points[2].y)
            for qpt in cubic_to_quadratics(p0, c1, c2, p3):
                cur.append(qpt)
            pen[0], pen[1] = p3
        elif t == 4:
            if len(cur) >= 3:
                x0, y0, _ = cur[0]
                xl, yl, onl = cur[-1]
                if onl and abs(xl - x0) < 0.5 and abs(yl - y0) < 0.5:
                    cur.pop()
                if len(cur) >= 3:
                    contours.append(list(cur))
            cur.clear()

    cg.CGPathApply(path, None, visit)
    if len(cur) >= 3:
        contours.append(list(cur))
    cg.CGPathRelease(path)

    tt_contours = []
    for c in contours:
        pts = [(int(round(x)), int(round(y)), on) for (x, y, on) in c]
        if len(pts) < 3:
            continue
        rev = [pts[0]] + list(reversed(pts[1:]))
        tt_contours.append(rev)
    return adv_w, tt_contours


def encode_simple_glyph(contours):
    if not contours:
        return b"", (0, 0, 0, 0), 0, 0
    end_pts = []
    flat = []
    for c in contours:
        flat.extend(c)
        end_pts.append(len(flat) - 1)
    xs = [p[0] for p in flat]
    ys = [p[1] for p in flat]
    xmin, ymin, xmax, ymax = min(xs), min(ys), max(xs), max(ys)

    header = struct.pack(">hhhhh", len(contours), xmin, ymin, xmax, ymax)
    end_bytes = b"".join(struct.pack(">H", ep) for ep in end_pts)
    instr = struct.pack(">H", 0)

    flags = bytearray()
    x_bytes = bytearray()
    y_bytes = bytearray()
    px, py = 0, 0
    for x, y, on in flat:
        dx = x - px
        dy = y - py
        px, py = x, y
        flags.append(0x01 if on else 0x00)
        x_bytes.extend(struct.pack(">h", dx))
        y_bytes.extend(struct.pack(">h", dy))

    raw = header + end_bytes + instr + bytes(flags) + bytes(x_bytes) + bytes(y_bytes)
    if len(raw) % 4 != 0:
        raw += b"\x00" * (4 - (len(raw) % 4))
    return raw, (xmin, ymin, xmax, ymax), len(flat), len(contours)


def build_cmap_format4(cp_to_gid):
    items = sorted(cp_to_gid.items())
    segs = []
    for cp, gid in items:
        if cp > 0xFFFF:
            continue
        delta = (gid - cp) & 0xFFFF
        if segs and segs[-1][1] + 1 == cp and segs[-1][2] == delta:
            segs[-1][1] = cp
        else:
            segs.append([cp, cp, delta])
    segs.append([0xFFFF, 0xFFFF, 1])

    seg_count = len(segs)
    seg_count_x2 = seg_count * 2
    search_range = 2 * (1 << (seg_count.bit_length() - 1))
    entry_selector = seg_count.bit_length() - 1
    range_shift = seg_count_x2 - search_range

    end_code = b"".join(struct.pack(">H", s[1]) for s in segs)
    start_code = b"".join(struct.pack(">H", s[0]) for s in segs)
    id_delta = b"".join(struct.pack(">H", s[2]) for s in segs)
    id_range_offset = b"\x00\x00" * seg_count

    sub = (
        struct.pack(">HHHH", 4, 16 + 8 * seg_count, 0, seg_count_x2)
        + struct.pack(">HHH", search_range, entry_selector, range_shift)
        + end_code
        + b"\x00\x00"
        + start_code
        + id_delta
        + id_range_offset
    )
    offset = 4 + 2 * 8
    return struct.pack(">HH", 0, 2) + struct.pack(">HHI", 0, 3, offset) + struct.pack(">HHI", 3, 1, offset) + sub


def calc_checksum(data: bytes) -> int:
    padded = data + b"\x00" * ((4 - len(data) % 4) % 4)
    s = 0
    for (val,) in struct.iter_unpack(">I", padded):
        s = (s + val) & 0xFFFFFFFF
    return s


def build_ttf(out_path: pathlib.Path):
    cf, cg, ct = load_coretext()
    kCFStringEncodingUTF8 = 0x08000100
    font_names = [b"PingFangSC-Medium", b"PingFangSC-Regular", b"STHeitiSC-Medium", b"Helvetica"]
    fonts = []
    cf_strs = []
    for nm in font_names:
        s = cf.CFStringCreateWithCString(None, nm, kCFStringEncodingUTF8)
        cf_strs.append(s)
        f = ct.CTFontCreateWithName(s, 1000.0, None)
        if f:
            fonts.append(f)

    extra_chars = "".join(
        p.read_text(encoding="utf-8")
        for p in sorted(pathlib.Path("examples/face_sculpt_3d").glob("*.xu"))
    )
    all_text = UI_TEXT_CORPUS + extra_chars
    codepoints = sorted({ord(ch) for ch in all_text if ord(ch) >= 0x80 and not ch.isspace()})

    notdef_contours = [[(80, 0, True), (80, 720, True), (620, 720, True), (620, 0, True)]]
    g0_bytes, g0_bb, g0_pts, g0_cnt = encode_simple_glyph(notdef_contours)

    glyf_chunks = [g0_bytes]
    hmtx_entries = [(700, 80)]
    cp_to_gid = {}

    global_xmin, global_ymin, global_xmax, global_ymax = g0_bb
    max_pts = g0_pts
    max_cnt = g0_cnt

    for cp in codepoints:
        adv_w, contours = extract_glyph_contours(cf, cg, ct, fonts, cp)
        g_bytes, bb, npts, ncnt = encode_simple_glyph(contours)
        gid = len(glyf_chunks)
        glyf_chunks.append(g_bytes)
        lsb = bb[0] if contours else 0
        hmtx_entries.append((adv_w, lsb))
        cp_to_gid[cp] = gid
        if contours:
            global_xmin = min(global_xmin, bb[0])
            global_ymin = min(global_ymin, bb[1])
            global_xmax = max(global_xmax, bb[2])
            global_ymax = max(global_ymax, bb[3])
            max_pts = max(max_pts, npts)
            max_cnt = max(max_cnt, ncnt)

    for f in fonts:
        cf.CFRelease(f)
    for s in cf_strs:
        cf.CFRelease(s)

    num_glyphs = len(glyf_chunks)
    loca_offsets = [0]
    for ch in glyf_chunks:
        loca_offsets.append(loca_offsets[-1] + len(ch))
    glyf_table = b"".join(glyf_chunks)
    loca_table = b"".join(struct.pack(">I", off) for off in loca_offsets)
    hmtx_table = b"".join(struct.pack(">Hh", adv, lsb) for adv, lsb in hmtx_entries)
    cmap_table = build_cmap_format4(cp_to_gid)

    head_table = struct.pack(
        ">IIIIHHQQhhhhHHhhh",
        0x00010000,
        0x00010000,
        0,
        0x5F0F3CF5,
        0x000B,
        1000,
        0, 0,
        global_xmin, global_ymin, global_xmax, global_ymax,
        0,
        8,
        2,
        1,
        0,
    )

    ascent = 860
    descent = -180
    line_gap = 60
    max_adv = max(a for a, _ in hmtx_entries)
    hhea_table = struct.pack(
        ">IhhhHhhhhhhhhhhhH",
        0x00010000,
        ascent,
        descent,
        line_gap,
        max_adv,
        global_xmin,
        global_xmin,
        global_xmax,
        1, 0, 0,
        0, 0, 0, 0,
        0,
        num_glyphs,
    )

    maxp_table = struct.pack(
        ">IH" + "H" * 13,
        0x00010000,
        num_glyphs,
        max_pts,
        max_cnt,
        0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0,
    )

    os2_table = struct.pack(
        ">HhHHHHhhhhhhhhhh10sIIII4sHHHhhhHHII",
        1, 600, 500, 5, 0,
        650, 600, 0, 140, 650, 600, 0, 480, 50, 260,
        0, b"\x00" * 10,
        0x00000003, 0x08000000, 0, 0,
        b"NEXS", 0x0040, 0x0020, max(codepoints),
        ascent, descent, line_gap, ascent, abs(descent),
        1, 0,
    )

    fam = "NexusWuxiaUI".encode("utf-16-be")
    name_records = []
    for name_id in (1, 2, 4, 6):
        name_records.append(struct.pack(">HHHHHH", 3, 1, 0x0409, name_id, len(fam), 0))
    name_table = struct.pack(">HHH", 0, len(name_records), 6 + 12 * len(name_records)) + b"".join(name_records) + fam

    post_table = struct.pack(">IIhhIIIII", 0x00030000, 0, -100, 50, 0, 0, 0, 0, 0)

    tables = {
        b"OS/2": os2_table,
        b"cmap": cmap_table,
        b"glyf": glyf_table,
        b"head": head_table,
        b"hhea": hhea_table,
        b"hmtx": hmtx_table,
        b"loca": loca_table,
        b"maxp": maxp_table,
        b"name": name_table,
        b"post": post_table,
    }

    ordered_tags = sorted(tables.keys())
    num_tables = len(ordered_tags)
    entry_sel = (num_tables).bit_length() - 1
    search_rng = (1 << entry_sel) * 16
    rng_shift = num_tables * 16 - search_rng

    sfnt_hdr = struct.pack(">IHHHH", 0x00010000, num_tables, search_rng, entry_sel, rng_shift)
    cur_off = 12 + 16 * num_tables
    dir_entries = []
    body_parts = []
    head_offset = 0

    for tag in ordered_tags:
        raw = tables[tag]
        chk = calc_checksum(raw)
        if tag == b"head":
            head_offset = cur_off
        pad_len = (4 - len(raw) % 4) % 4
        dir_entries.append(struct.pack(">4sIII", tag, chk, cur_off, len(raw)))
        body_parts.append(raw + b"\x00" * pad_len)
        cur_off += len(raw) + pad_len

    font_bytes = bytearray(sfnt_hdr + b"".join(dir_entries) + b"".join(body_parts))
    total_chk = calc_checksum(bytes(font_bytes))
    adj = (0xB1B0AFBA - total_chk) & 0xFFFFFFFF
    struct.pack_into(">I", font_bytes, head_offset + 8, adj)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(bytes(font_bytes))
    print(f"Wrote {out_path} ({len(font_bytes)} bytes, {num_glyphs} vector glyphs)")


if __name__ == "__main__":
    dst = pathlib.Path("examples/face_sculpt_3d/assets/wuxia_ui_cjk.ttf")
    build_ttf(dst)
