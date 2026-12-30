"""v4.16（F149 第一階段）：用顯示卡（OpenGL）把照片影片「放到畫面上」並疊起來。

CPU 原本每一格都要：照片 warpAffine（縮放、移動、旋轉）→ 跟下面的畫面混合。這兩步最常見也最吃 CPU。
這裡改成：照片上傳成顯示卡的貼圖（照片只傳一次，之後每格只要畫一次），在顯示卡上算位置、透明度、疊合；
需要 CPU 的步驟（轉場、調整圖層、特效…）來的時候才把畫面拿回 CPU，做完再送回顯示卡。

- Windows 用一般的 OpenGL（顯示卡驅動）；Linux 測試用 EGL（Mesa llvmpipe 軟體 OpenGL 也能跑，用來驗證畫面一樣）。
- 開程式時 accel.plan 會用同一張測試畫面比 CPU 和顯示卡的結果（差很小才用）和速度。
- 任何錯誤：這個 Engine 就改回 CPU（engine 會接住），影片一定輸出得出來。
- AV_GL=0 或設定「算畫面用顯示卡：不使用」→ 不用。
"""
from __future__ import annotations

import os
import time

import numpy as np

_VS = """
#version 330
in vec2 pos;
void main() { gl_Position = vec4(pos, 0.0, 1.0); }
"""

# 每個畫布像素 (x, y)（左上角原點、整數是像素中心）→ 來源像素 = Minv * (x, y, 1)
_FS = """
#version 330
uniform sampler2D tex;
uniform vec2 src_size;
uniform mat3 minv;          // 畫布像素 → 來源像素
uniform float opacity;
uniform int clamp_edge;     // 1 = 邊緣延伸（蓋滿畫面時），0 = 外面透明
uniform int zero_out;       // 1 = 畫到轉場的圖層：照片外面填黑（跟 CPU 一樣；填邊緣顏色的話，轉場混合時黑邊會出現殘影）
uniform int bmode;          // 0 一般、1 濾色/加亮（先乘透明度）、2 正片疊底
uniform int grade;          // v4.18：1 = 在顯示卡上調色（亮度/對比/色溫…查表、飽和、暗角）
uniform sampler2D lut;      // 256×1 查表（跟 fx._lut 一樣）
uniform int use_lut;
uniform float sat;
uniform float vig;
uniform sampler3D lut3;     // v4.18：3D 調色表（color.apply_lut），x=R y=G z=B
uniform int use_lut3;
uniform int lut3_shift;     // 128 格 = 1、64 格 = 2
uniform float lut3_amt;
uniform sampler2D basetex;  // v4.19：其他混合模式（變亮/變暗/加亮/差異/疊加/柔光）要讀下面的畫面
uniform int xmode;          // 0 = 用固定的混合；1 變亮 2 變暗 3 加亮 4 差異 5 疊加 6 柔光
vec3 xblend(vec3 b, vec3 t, int m) {       // 跟 fx._blend8 一樣
    if (m == 1) return max(b, t);
    if (m == 2) return min(b, t);
    if (m == 3) return min(b + t, vec3(1.0));
    if (m == 4) return abs(b - t);
    if (m == 5) {
        vec3 lo = 2.0 * b * t, hi = vec3(1.0) - 2.0 * (vec3(1.0) - b) * (vec3(1.0) - t);
        return floor(mix(hi, lo, step(b * 255.0, vec3(127.5))) * 255.0 + 1e-3) / 255.0;
    }
    return floor(((vec3(1.0) - 2.0 * t) * b * b + 2.0 * t * b) * 255.0 + 1e-3) / 255.0;
}
out vec4 color;
void main() {
    vec2 p = gl_FragCoord.xy - vec2(0.5);
    vec3 s = minv * vec3(p, 1.0);
    vec2 uv = (s.xy + vec2(0.5)) / src_size;
    float inside = 1.0;
    if (clamp_edge == 0) {
        // 跟 cv2.warpAffine(BORDER_CONSTANT) 一樣：邊緣半個像素內慢慢變透明
        vec2 d = min(s.xy + vec2(1.0), src_size - s.xy);
        inside = clamp(min(d.x, d.y), 0.0, 1.0);
        uv = clamp(uv, vec2(0.0), vec2(1.0));
    }
    vec4 c = texture(tex, uv);
    if (grade == 1) {
        vec3 g = c.rgb;
        if (use_lut == 1) {
            ivec3 ix = ivec3(clamp(floor(g * 255.0 + 0.5), 0.0, 255.0));
            g = vec3(texelFetch(lut, ivec2(ix.r, 0), 0).r, texelFetch(lut, ivec2(ix.g, 0), 0).g,
                     texelFetch(lut, ivec2(ix.b, 0), 0).b);
        }
        if (sat != 0.0) {
            float gy = dot(g, vec3(0.299, 0.587, 0.114));
            g = clamp(g * (1.0 + sat) - vec3(gy) * sat, 0.0, 1.0);
        }
        if (vig > 0.0) {
            vec2 q = vec2(-1.0) + 2.0 * s.xy / max(vec2(1.0), src_size - vec2(1.0));
            float d = length(q) / 1.41421356;
            float m = clamp(1.0 - pow(d, 2.2), 0.0, 1.0);
            g = g * (1.0 - vig * (1.0 - m));
        }
        if (use_lut3 == 1) {
            ivec3 q8 = ivec3(clamp(floor(g * 255.0 + 0.5), 0.0, 255.0)) >> lut3_shift;
            vec3 l = texelFetch(lut3, q8, 0).rgb;
            g = mix(g, l, lut3_amt);
        }
        c.rgb = g;
    }
    if (zero_out == 1) c.rgb *= inside;
    float a = c.a * inside * opacity;
    if (xmode > 0) {
        vec3 b = texelFetch(basetex, ivec2(gl_FragCoord.xy), 0).rgb;
        vec3 t8 = floor(c.rgb * 255.0 + 0.5) / 255.0;
        color = vec4(mix(b, xblend(b, t8, xmode), a), 1.0);
        return;
    }
    if (bmode == 1) color = vec4(c.rgb * a, a);
    else if (bmode == 2) color = vec4(vec3(1.0 - a) + a * c.rgb, a);
    else color = vec4(c.rgb, a);
}
"""


# v4.18（F149 第二階段）：常用轉場在顯示卡上算。A、B 兩層先各畫到一張透明圖層（跟 CPU 的 (rgb, alpha) 一樣），
# 再用下面的公式混合（每一種都照 fx._transition 的 CPU 公式寫），最後疊到畫布上。
_TFS = """
#version 330
uniform sampler2D ta;
uniform sampler2D tb;
uniform vec2 size;
uniform int kind;
uniform float e;
uniform float k2;           // 黑場/白場用的 k、閃白的 flash
uniform int has_a;
uniform vec2 dvec;          // 滑入/推的方向（像素）
uniform mat3 zinv;          // 放大/縮小/旋轉進入：畫布 → B 的來源
uniform float col;
uniform int first_half;     // 黑場/白場：前半段（Python 決定，避免 float 精度在 0.5 附近判斷不同）
uniform int bmode;
uniform sampler2D tm;       // v4.19：遮罩轉場（kind 15）每格的遮罩（CPU 算好傳上來）
uniform sampler2D basetex;  // v4.19：其他混合模式（變亮/變暗/加亮/差異/疊加/柔光）要讀下面的畫面
uniform int xmode;          // 0 = 用固定的混合；1 變亮 2 變暗 3 加亮 4 差異 5 疊加 6 柔光
vec3 xblend(vec3 b, vec3 t, int m) {       // 跟 fx._blend8 一樣
    if (m == 1) return max(b, t);
    if (m == 2) return min(b, t);
    if (m == 3) return min(b + t, vec3(1.0));
    if (m == 4) return abs(b - t);
    if (m == 5) {
        vec3 lo = 2.0 * b * t, hi = vec3(1.0) - 2.0 * (vec3(1.0) - b) * (vec3(1.0) - t);
        return floor(mix(hi, lo, step(b * 255.0, vec3(127.5))) * 255.0 + 1e-3) / 255.0;
    }
    return floor(((vec3(1.0) - 2.0 * t) * b * b + 2.0 * t * b) * 255.0 + 1e-3) / 255.0;
}
out vec4 color;

vec4 fetch(sampler2D t, vec2 q) {          // 跟 cv2.warpAffine(BORDER_CONSTANT) 一樣：雙線性、外面是 0
    vec2 f = floor(q);
    vec2 w = q - f;
    ivec2 i = ivec2(f);
    ivec2 sz = ivec2(size);
    vec4 r = vec4(0.0);
    for (int dy = 0; dy < 2; dy++) for (int dx = 0; dx < 2; dx++) {
        ivec2 j = i + ivec2(dx, dy);
        float ww = (dx == 1 ? w.x : 1.0 - w.x) * (dy == 1 ? w.y : 1.0 - w.y);
        if (j.x >= 0 && j.y >= 0 && j.x < sz.x && j.y < sz.y && ww > 0.0) r += ww * texelFetch(t, j, 0);
    }
    return r;
}
vec4 fetch2(sampler2D t, vec2 q, int sm, ivec4 rc) {   // v4.19：只取一塊（sm 1 = 方框）或斜線的一邊（2 上、3 下，只影響 alpha）
    vec2 f = floor(q);
    vec2 w = q - f;
    ivec2 i = ivec2(f);
    ivec2 sz = ivec2(size);
    vec4 r = vec4(0.0);
    for (int dy = 0; dy < 2; dy++) for (int dx = 0; dx < 2; dx++) {
        ivec2 j = i + ivec2(dx, dy);
        float ww = (dx == 1 ? w.x : 1.0 - w.x) * (dy == 1 ? w.y : 1.0 - w.y);
        if (j.x >= 0 && j.y >= 0 && j.x < sz.x && j.y < sz.y && ww > 0.0) {
            vec4 v = texelFetch(t, j, 0);
            if (sm == 1 && (j.x < rc.x || j.y < rc.y || j.x >= rc.z || j.y >= rc.w)) v = vec4(0.0);
            if (sm >= 2) {
                float xx = float(j.x) / max(1.0, size.x - 1.0), yy = float(j.y) / max(1.0, size.y - 1.0);
                bool up = yy < 1.0 - xx;
                if ((sm == 2) != up) v.a = 0.0;
            }
            r += ww * v;
        }
    }
    return r;
}
vec4 over(vec4 top, vec4 bot) { return vec4(bot.rgb * (1.0 - top.a) + top.rgb * top.a, max(top.a, bot.a)); }

void main() {
    vec2 q = gl_FragCoord.xy - vec2(0.5);
    ivec2 iq = ivec2(q);
    vec4 A = texelFetch(ta, iq, 0);
    vec4 B = texelFetch(tb, iq, 0);
    vec4 o;
    float W = size.x, H = size.y;
    if (kind == 0) {                                  // 淡入淡出
        o = mix(A, B, e);
    } else if (kind == 1) {                           // 黑場/白場過渡
        if (first_half == 1) {
            o.rgb = A.rgb * (1.0 - k2) + vec3(col) * k2;
            o.a = has_a == 1 ? max(A.a, B.a * k2) : k2;
        } else {
            o.rgb = vec3(col) * (1.0 - k2) + B.rgb * k2;
            o.a = has_a == 1 ? 1.0 : B.a;
        }
    } else if (kind == 2) {                           // 閃白
        o = mix(A, B, e);
        o.rgb = o.rgb * (1.0 - k2) + vec3(k2);
    } else if (kind == 3) {                           // 滑入
        o = over(fetch(tb, q - dvec * (1.0 - e)), A);
    } else if (kind == 4) {                           // 推
        o = over(fetch(tb, q + dvec * (1.0 - e)), fetch(ta, q - dvec * e));
    } else if (kind >= 5 && kind <= 7) {              // 左擦除/右擦除/對角擦除
        float xx = q.x / max(1.0, W - 1.0), yy = q.y / max(1.0, H - 1.0);
        float f = kind == 5 ? 1.0 - xx : (kind == 6 ? xx : (xx + yy) / 2.0);
        o = mix(A, B, clamp((e * 1.06 - f) / 0.06, 0.0, 1.0));
    } else if (kind >= 8 && kind <= 10) {             // 圓形展開/圓形收合/菱形展開
        vec2 c = vec2(W / 2.0, H / 2.0);
        float d, maxd;
        if (kind == 10) { d = abs(q.x - c.x) / W + abs(q.y - c.y) / H; maxd = 1.0; }
        else { d = length(q - c); maxd = length(c); }
        float r = (kind == 9 ? 1.0 - e : e) * maxd * 1.02;
        float m = clamp((r - d) / (maxd * 0.03), 0.0, 1.0);
        if (kind == 9) m = 1.0 - m;
        o = mix(A, B, m);
    } else if (kind == 11) {                          // 放大/縮小/旋轉進入
        vec3 sq = zinv * vec3(q, 1.0);
        vec4 b = fetch(tb, sq.xy);
        b.a *= e;
        o = over(b, A);
    } else if (kind == 12) {                          // 百葉窗
        float per = H / 10.0;
        float yy = mod(q.y, per) / per;
        o = mix(A, B, clamp((e * 1.05 - yy) / 0.05, 0.0, 1.0));
    } else if (kind == 13) {                          // 水平開門
        float xx = abs(-1.0 + 2.0 * q.x / max(1.0, W - 1.0));
        o = mix(A, B, clamp((e * 1.05 - xx) / 0.05, 0.0, 1.0));
    } else if (kind == 16) {                          // 閃黑（v4.19）
        o = mix(A, B, col);
        o.rgb = o.rgb * (1.0 - k2);
    } else if (kind == 17) {                          // 頁面滑出（v4.19）
        o = over(fetch(ta, q + vec2(W * e, 0.0)), B);
    } else if (kind == 18) {                          // 四塊分割（v4.19）
        o = B;
        int w2 = int(W) / 2, h2 = int(H) / 2;
        for (int k = 0; k < 4; k++) {
            int bx = k % 2, by = k / 2;
            ivec4 rc = ivec4(bx == 0 ? 0 : w2, by == 0 ? 0 : h2, bx == 0 ? w2 : int(W), by == 0 ? h2 : int(H));
            vec2 sh = vec2(float(bx == 0 ? -1 : 1) * e * float(w2), float(by == 0 ? -1 : 1) * e * float(h2));
            o = over(fetch2(ta, q - sh, 1, rc), o);
        }
    } else if (kind == 19) {                          // 對角分割（v4.19）
        o = B;
        vec2 sh = vec2(e * W * 0.7, e * H * 0.7);
        o = over(fetch2(ta, q + sh, 2, ivec4(0)), o);
        o = over(fetch2(ta, q - sh, 3, ivec4(0)), o);
    } else if (kind == 15) {                          // 遮罩轉場（直向百葉窗、棋盤格、愛心展開…、像素溶解）
        vec3 m = texelFetch(tm, iq, 0).rgb;
        o = vec4(A.rgb * (vec3(1.0) - m) + B.rgb * m, A.a * (1.0 - m.r) + B.a * m.r);
    } else {                                          // 垂直開門
        float yy = abs(-1.0 + 2.0 * q.y / max(1.0, H - 1.0));
        o = mix(A, B, clamp((e * 1.05 - yy) / 0.05, 0.0, 1.0));
    }
    float a = clamp(o.a, 0.0, 1.0);
    if (xmode > 0) {
        vec3 b = texelFetch(basetex, ivec2(gl_FragCoord.xy), 0).rgb;
        vec3 t8 = floor(o.rgb * 255.0 + 0.5) / 255.0;
        color = vec4(mix(b, xblend(b, t8, xmode), a), 1.0);
        return;
    }
    if (bmode == 1) color = vec4(o.rgb * a, a);
    else if (bmode == 2) color = vec4(vec3(1.0 - a) + a * o.rgb, a);
    else color = vec4(o.rgb, a);
}
"""

# 顯示卡會做的轉場 → shader 的 kind
TRANS = {"淡入淡出": 0, "無": 0, "黑場過渡": 1, "白場過渡": 1, "閃白": 2,
         "左滑入": 3, "右滑入": 3, "上滑入": 3, "下滑入": 3, "向左推": 4, "向右推": 4, "向上推": 4, "向下推": 4,
         "左擦除": 5, "右擦除": 6, "對角擦除": 7, "圓形展開": 8, "圓形收合": 9, "菱形展開": 10,
         "放大進入": 11, "縮小進入": 11, "旋轉進入": 11, "百葉窗": 12, "水平開門": 13, "垂直開門": 14}
# v4.19：遮罩跟畫面內容無關的轉場：CPU 只算遮罩（很快），混合在顯示卡上做
MASK_FX2 = ("直向百葉窗", "棋盤格", "愛心展開", "星形展開", "時鐘擦除", "墨水暈開", "煙霧溶解", "方格擴散",
            "圓點轉場", "斜線條擦除", "十字展開", "波浪擦除", "三角擦除")
MASK_FX = ("像素溶解", "顆粒溶解")
for _n in MASK_FX2 + MASK_FX:
    TRANS[_n] = 15
TRANS["閃黑"] = 16
TRANS["頁面滑出"] = 17
TRANS["四塊分割"] = 18
TRANS["對角分割"] = 19
_NOISE: dict = {}


def mask_of(name: str, p: float, W: int, H: int):
    """遮罩轉場這一格的遮罩（H×W 或 H×W×3，0~1），跟 CPU 的 fx2._mix / fx._transition 用同一個。"""
    if name in MASK_FX:
        from .fx import ease
        key = (name, W, H)
        noise = _NOISE.get(key)
        if noise is None:
            import cv2
            if name == "像素溶解":
                bs = max(4, W // 48)
                small = np.random.default_rng(11).random((H // bs + 1, W // bs + 1)).astype(np.float32)
                noise = cv2.resize(small, (W, H), interpolation=cv2.INTER_NEAREST)
            else:
                noise = np.random.default_rng(12).random((H, W)).astype(np.float32)
            if len(_NOISE) > 6:
                _NOISE.clear()
            _NOISE[key] = noise
        return (noise < ease(p)).astype(np.float32)
    from . import fx2
    fx2._MIXCAP.on = True
    fx2._MIXCAP.m = None
    try:
        fx2._T[name](None, None, None, None, p, W, H)
        m = fx2._MIXCAP.m
    finally:
        fx2._MIXCAP.on = False
        fx2._MIXCAP.m = None
    if m is None:
        raise RuntimeError("沒有遮罩")
    return np.asarray(m, np.float32)


def grade_of(prm: dict, c=None, fine: bool = True):
    """調色參數 → 顯示卡能做的 (查表 256×3 或 None, 飽和, 暗角)；有顯示卡做不到的（特殊濾鏡、模糊、銳利、顆粒、降噪）回傳 None。"""
    if prm.get("special"):
        return None
    for k in ("pdenoise", "blur", "sharpen", "grain"):
        if abs(prm.get(k, 0.0) or 0.0) > 0.01:
            return None
    from . import fx
    lut = None
    if any(abs(prm[k]) > 1e-3 for k in ("brightness", "contrast", "highlights", "shadows", "temperature", "tint")):
        lut = fx._lut(round(prm["brightness"], 3), round(prm["contrast"], 3), round(prm["highlights"], 3),
                      round(prm["shadows"], 3), round(prm["temperature"], 3), round(prm["tint"], 3))
    s = float(prm.get("saturation", 0.0))
    v = float(prm.get("vignette", 0.0))
    l3 = None
    if c is not None:
        from . import color
        if color.has_grade(c):
            # 只有 3D 調色表（LUT）顯示卡做；曲線、HSL、色輪、色彩比對、美顏交回 CPU
            if c.match or c.beauty_smooth > 0 or c.beauty_white > 0 or color._curves_active(c.curves) \
                    or any(any(abs(x) > 1e-3 for x in vv) for vv in c.hsl.values()) \
                    or any(any(abs(x) > 1e-3 for x in vv) for vv in c.wheels.values()):
                return None
            if c.lut and c.lut_amount > 0.01:
                try:
                    color._lut64(c.lut)
                except Exception:
                    return None
                l3 = (c.lut, float(min(1.0, c.lut_amount)), bool(fine))
    return (lut, s if abs(s) > 1e-3 else 0.0, v if v > 0.01 else 0.0, l3)


# v4.22（F149 第三階段）：畫面算好後直接在顯示卡上轉成編碼器要的 YUV 4:2:0（BT.601 有限範圍，跟 ffmpeg 預設一樣），
# 只拿回一半的資料、ffmpeg 也不用再轉格式。Y 一個像素一個；U、V 每 2×2 像素平均一次。
_YFS = """
#version 330
uniform sampler2D src;
out vec4 color;
void main() {
    vec3 c = texelFetch(src, ivec2(gl_FragCoord.xy), 0).rgb * 255.0;
    float y = 0.256788 * c.r + 0.504129 * c.g + 0.097906 * c.b + 16.0;
    color = vec4(floor(y + 0.5) / 255.0, 0.0, 0.0, 1.0);
}
"""
_UVFS = """
#version 330
uniform sampler2D src;
layout(location = 0) out vec4 cu;
layout(location = 1) out vec4 cv;
void main() {
    ivec2 q = ivec2(gl_FragCoord.xy) * 2;
    vec3 c = (texelFetch(src, q, 0).rgb + texelFetch(src, q + ivec2(1, 0), 0).rgb
              + texelFetch(src, q + ivec2(0, 1), 0).rgb + texelFetch(src, q + ivec2(1, 1), 0).rgb) * (255.0 / 4.0);
    float u = -0.148223 * c.r - 0.290993 * c.g + 0.439216 * c.b + 128.0;
    float v = 0.439216 * c.r - 0.367788 * c.g - 0.071427 * c.b + 128.0;
    cu = vec4(floor(clamp(u, 0.0, 255.0) + 0.5) / 255.0, 0.0, 0.0, 1.0);
    cv = vec4(floor(clamp(v, 0.0, 255.0) + 0.5) / 255.0, 0.0, 0.0, 1.0);
}
"""


def rgb_to_i420(rgb: np.ndarray) -> bytes:
    """CPU 版（同樣的公式）：畫面在 CPU 時用，跟顯示卡轉的一樣。"""
    import cv2
    rgb = np.ascontiguousarray(rgb)
    h, w = rgb.shape[:2]
    y = cv2.transform(rgb.astype(np.float32), _MY)[:, :, 0] + 16.5
    half = cv2.resize(rgb.astype(np.float32), (w // 2, h // 2), interpolation=cv2.INTER_AREA)
    uv = cv2.transform(half, _MUV)[:, :, :2] + 128.5
    y8 = np.clip(y, 0, 255).astype(np.uint8)
    uv8 = np.clip(uv, 0, 255).astype(np.uint8)
    return y8.tobytes() + uv8[:, :, 0].tobytes() + uv8[:, :, 1].tobytes()


_MY = np.float32([[0.256788, 0.504129, 0.097906], [0, 0, 0], [0, 0, 0]])
_MUV = np.float32([[-0.148223, -0.290993, 0.439216], [0.439216, -0.367788, -0.071427], [0, 0, 0]])


def tex_budget_mb() -> int:
    """貼圖快取最多用多少顯示記憶體：顯示卡記憶體的 1/3（最少 192MB、最多 3GB）。"""
    v = _TEXB.get("mb")
    if v is None:
        try:
            from .gpu import best_adapter
            vram = (best_adapter() or {}).get("vram_mb", 0) or 1024
        except Exception:
            vram = 1024
        v = _TEXB["mb"] = int(max(192, min(3072, vram / 3)))
    return v


_TEXB = {}


class GLLayer:
    """一層等著在顯示卡上畫的圖：來源 rgb（H×W×3 uint8）＋ alpha（或 None）＋ 2×3 矩陣（來源→畫布）。"""
    __slots__ = ("rgb", "alpha", "M", "opacity", "clamp", "key", "area", "mode", "grade", "under")

    def __init__(self, rgb, alpha, M, opacity, clamp, key, area, mode="一般", grade=None):
        self.rgb, self.alpha, self.M, self.opacity, self.clamp, self.key, self.area = rgb, alpha, M, opacity, clamp, key, area
        self.mode = mode
        self.grade = grade              # v4.18：grade_of() 的結果（在顯示卡上調色）
        self.under = None               # v4.19：先畫在下面的圖層（模糊背景的底圖）


# 顯示卡做得一模一樣的混合模式（跟 fx.composite 同樣的公式）：名稱 → (shader 模式, 來源係數, 目的係數)
_ONE, _ZERO, _SA, _OMSA, _SC, _OMSC = 1, 0, 0x0302, 0x0303, 0x0300, 0x0301
BLENDS = {"一般": (0, _SA, _OMSA), "濾色": (1, _ONE, _OMSC), "正片疊底": (2, _ZERO, _SC)}
# v4.19：其他混合模式在 shader 裡讀下面的畫面自己算（先把畫布複製一份當 basetex）
XBLENDS = {"變亮": 1, "變暗": 2, "加亮": 3, "差異": 4, "疊加": 5, "柔光": 6}
ALL_BLENDS = tuple(BLENDS) + tuple(XBLENDS)


class GLCompositor:
    def __init__(self, W: int, H: int):
        import moderngl
        if os.name == "nt":
            self.ctx = moderngl.create_standalone_context()
        else:
            try:
                self.ctx = moderngl.create_standalone_context(backend="egl")
            except Exception:
                self.ctx = moderngl.create_standalone_context()
        self._BLEND = moderngl.BLEND
        self.W, self.H = W, H
        ctx = self.ctx
        self.canvas_tex = ctx.texture((W, H), 3, dtype="f1")
        self.fbo = ctx.framebuffer(color_attachments=[self.canvas_tex])
        self.prog = ctx.program(vertex_shader=_VS, fragment_shader=_FS)
        # 每個取樣器固定一個單元（不同種類的取樣器放同一個單元，畫的時候會整個失敗）
        self.prog["tex"].value = 0
        self.prog["lut"].value = 1
        self.prog["lut3"].value = 4
        self.prog["basetex"].value = 5
        self.prog["xmode"].value = 0
        self.base_tex = None                # v4.19：其他混合模式、調整圖層用的「下面畫面」複本
        quad = np.array([-1, -1, 1, -1, -1, 1, 1, 1], np.float32)
        self.vbo = ctx.buffer(quad.tobytes())
        self.vao = ctx.vertex_array(self.prog, [(self.vbo, "2f", "pos")])
        self.texcache: dict = {}            # key → (來源陣列參考, alpha 參考, 貼圖)
        self.lutcache: dict = {}            # 查表 bytes → 貼圖
        self.tprog = ctx.program(vertex_shader=_VS, fragment_shader=_TFS)
        self.tvao = ctx.vertex_array(self.tprog, [(self.vbo, "2f", "pos")])
        self.tprog["basetex"].value = 5
        self.tprog["tm"].value = 6
        self.mask_tex = None
        self.tprog["xmode"].value = 0
        self.layers = []                    # 轉場用的兩張透明圖層（第一次用才開）
        self.where = "cpu"                  # 畫面現在在哪：cpu / gpu
        self.stats = {"draw": 0, "upload": 0, "sync": 0}
        try:
            self.max_tex = int(ctx.info.get("GL_MAX_TEXTURE_SIZE", 8192))
        except Exception:
            self.max_tex = 8192

    # ---- 畫面在 CPU 和顯示卡之間搬
    def to_gpu(self, canvas: np.ndarray):
        self.canvas_tex.write(np.ascontiguousarray(canvas).tobytes(), alignment=1)
        self.where = "gpu"
        self.stats["sync"] += 1

    def clear(self, rgb):
        """畫布只有背景色：直接用顏色清除（不用上傳整張）。"""
        self.fbo.use()
        self.fbo.clear(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0, 1.0)
        self.where = "gpu"

    def to_cpu(self, canvas: np.ndarray):
        data = self.fbo.read(components=3, alignment=1)
        canvas[:] = np.frombuffer(data, np.uint8).reshape(self.H, self.W, 3)
        self.where = "cpu"
        self.stats["sync"] += 1

    def read_yuv(self) -> bytes:
        """v4.22：畫面在顯示卡上直接轉成 YUV 4:2:0 再拿回來（Y、U、V 三塊接在一起，ffmpeg yuv420p 的排法）。"""
        if self.where != "gpu":
            raise RuntimeError("畫面不在顯示卡上")
        ctx, W, H = self.ctx, self.W, self.H
        if getattr(self, "_yuv", None) is None:
            yp = ctx.program(vertex_shader=_VS, fragment_shader=_YFS)
            up = ctx.program(vertex_shader=_VS, fragment_shader=_UVFS)
            yt = ctx.texture((W, H), 1, dtype="f1")
            ut = ctx.texture((W // 2, H // 2), 1, dtype="f1")
            vt = ctx.texture((W // 2, H // 2), 1, dtype="f1")
            yf = ctx.framebuffer(color_attachments=[yt])
            uf = ctx.framebuffer(color_attachments=[ut, vt])
            self._yuv = (yp, up, yt, ut, vt, yf, uf, ctx.vertex_array(yp, [(self.vbo, "2f", "pos")]),
                         ctx.vertex_array(up, [(self.vbo, "2f", "pos")]))
        yp, up, yt, ut, vt, yf, uf, yva, uva = self._yuv
        ctx.disable(self._BLEND)
        self.canvas_tex.use(7)
        yp["src"].value = 7
        up["src"].value = 7
        yf.use()
        yva.render(mode=0x0005)
        uf.use()
        uva.render(mode=0x0005)
        out = yf.read(components=1, alignment=1) + uf.read(components=1, alignment=1, attachment=0) \
            + uf.read(components=1, alignment=1, attachment=1)
        self.fbo.use()
        self.stats["yuv"] = self.stats.get("yuv", 0) + 1
        return out

    def _snap_base(self):
        """v4.19：把現在的畫布複製一份（給其他混合模式、調整圖層讀「下面的畫面」）"""
        if self.base_tex is None:
            self.base_tex = self.ctx.texture((self.W, self.H), 3, dtype="f1")
            self.base_tex.filter = (0x2600, 0x2600)
            self.base_tex.repeat_x = self.base_tex.repeat_y = False
        self.ctx.copy_framebuffer(self.base_tex, self.fbo)
        self.base_tex.use(5)
        self.stats["snap"] = self.stats.get("snap", 0) + 1

    # ---- 畫一層
    def _texture(self, L: GLLayer):
        hit = self.texcache.get(L.key) if L.key is not None else None
        if hit is not None and hit[0] is L.rgb and hit[1] is L.alpha:
            return hit[2]
        h, w = L.rgb.shape[:2]
        rgba = np.empty((h, w, 4), np.uint8)
        rgba[..., :3] = L.rgb
        rgba[..., 3] = 255 if L.alpha is None else L.alpha
        old = self.texcache.get(L.key) if L.key is not None else None
        if old is not None and old[2].size == (w, h):     # 同一個片段（影片每格）：同一張貼圖改內容就好
            tex = old[2]
            tex.write(rgba.tobytes(), alignment=1)
            self.texcache[L.key] = (L.rgb, L.alpha, tex)
            if L.area:
                tex.build_mipmaps()
                tex.filter = (0x2703, 0x2601)
            else:
                tex.filter = (0x2601, 0x2601)
            self.stats["upload"] += 1
            return tex
        tex = self.ctx.texture((w, h), 4, rgba.tobytes(), alignment=1)
        if L.area:                          # 縮小很多（像 INTER_AREA）：用 mipmap
            tex.build_mipmaps()
            tex.filter = (0x2703, 0x2601)   # LINEAR_MIPMAP_LINEAR, LINEAR
        else:
            tex.filter = (0x2601, 0x2601)   # LINEAR
        tex.repeat_x = tex.repeat_y = False
        self.stats["upload"] += 1
        if L.key is not None:
            old = self.texcache.pop(L.key, None)
            if old is not None:
                old[2].release()
            self.texcache[L.key] = (L.rgb, L.alpha, tex)
            # 太多張、或佔的顯示記憶體超過預算（顯示記憶體的 1/3，最少 192MB）：最舊的先放掉
            budget = tex_budget_mb() * 1024 * 1024
            while len(self.texcache) > 1 and (len(self.texcache) > 48 or
                                              sum(t[2].width * t[2].height * 4 for t in self.texcache.values()) > budget):
                k0 = next(iter(self.texcache))
                self.texcache.pop(k0)[2].release()
        return tex

    def _lut_tex(self, lut):
        b = np.ascontiguousarray(lut, np.uint8).tobytes()
        t = self.lutcache.get(b)
        if t is None:
            t = self.ctx.texture((256, 1), 3, b, alignment=1)
            t.filter = (0x2600, 0x2600)     # NEAREST
            if len(self.lutcache) > 32:
                k0 = next(iter(self.lutcache))
                t0 = self.lutcache.pop(k0)
                (t0[0] if isinstance(t0, tuple) else t0).release()
            self.lutcache[b] = t
        return t

    def _lut3_tex(self, name, fine):
        key = ("3d", name, fine)
        hit = self.lutcache.get(key)
        if hit is None:
            from . import color
            t = color._lut128(name) if fine else color._lut64(name)[0]
            n = int(round(t.shape[0] ** (1 / 3)))
            tex = self.ctx.texture3d((n, n, n), 3, np.ascontiguousarray(t, np.uint8).tobytes(), alignment=1)
            tex.filter = (0x2600, 0x2600)
            hit = (tex, 1 if n == 128 else 2)
            self.lutcache[key] = hit
        return hit

    def draw(self, L: GLLayer, target=None, over: bool = False):
        if L.under is not None:
            self.draw(L.under, target)
            over = target is not None       # 透明圖層：照片疊在底圖上（不是取代）
        tex = self._texture(L)
        M = np.vstack([np.asarray(L.M, np.float64), [0, 0, 1]])
        Minv = np.linalg.inv(M)
        h, w = L.rgb.shape[:2]
        self.prog["src_size"].value = (float(w), float(h))
        self.prog["minv"].write(Minv.T.astype(np.float32).tobytes())      # GLSL 是直行優先
        self.prog["opacity"].value = float(max(0.0, min(1.0, L.opacity)))
        self.prog["clamp_edge"].value = 1 if L.clamp else 0
        self.prog["zero_out"].value = 1 if target is not None and not over and not L.clamp else 0
        bm, bs, bd = BLENDS.get(L.mode, BLENDS["一般"])
        self.prog["bmode"].value = bm if target is None else 0
        xm = XBLENDS.get(L.mode, 0) if target is None else 0
        self.prog["xmode"].value = xm
        gr = L.grade
        self.prog["grade"].value = 1 if gr is not None else 0
        if gr is not None:
            self.prog["use_lut"].value = 1 if gr[0] is not None else 0
            self.prog["sat"].value = float(gr[1])
            self.prog["vig"].value = float(gr[2])
            if gr[0] is not None:
                self._lut_tex(gr[0]).use(1)
                self.prog["lut"].value = 1
            l3 = gr[3] if len(gr) > 3 else None
            self.prog["use_lut3"].value = 1 if l3 is not None else 0
            if l3 is not None:
                t3, sh = self._lut3_tex(l3[0], l3[2])
                t3.use(4)
                self.prog["lut3"].value = 4
                self.prog["lut3_shift"].value = sh
                self.prog["lut3_amt"].value = l3[1]
        if target is None and xm:
            self._snap_base()
            self.fbo.use()
            self.ctx.disable(self._BLEND)   # shader 自己混合好了
        elif target is None:
            self.fbo.use()
            self.ctx.enable(self._BLEND)    # moderngl 的旗標（不是 GL 的數字）
            self.ctx.blend_func = (bs, bd, 0, 1)            # 畫布 alpha 不變
        elif over:                          # 透明圖層上「疊上去」：顏色混合、alpha 合起來
            target.use()
            self.ctx.enable(self._BLEND)
            self.ctx.blend_func = (_SA, _OMSA, _ONE, _OMSA)
        else:                               # 畫到轉場用的透明圖層：不混合，留下 (rgb, alpha)
            target.use()
            self.ctx.disable(self._BLEND)
        self.ctx.viewport = (0, 0, self.W, self.H)
        tex.use(0)
        self.prog["tex"].value = 0
        self.vao.render(mode=0x0005)        # TRIANGLE_STRIP
        if target is not None or xm:
            self.ctx.enable(self._BLEND)
        self.prog["xmode"].value = 0
        if L.key is None:
            tex.release()
        self.stats["draw"] += 1

    # ---- v4.18 轉場
    def _layer_fbos(self):
        if not self.layers:
            for _ in range(2):
                t = self.ctx.texture((self.W, self.H), 4, dtype="f1")
                t.filter = (0x2600, 0x2600)
                self.layers.append((t, self.ctx.framebuffer(color_attachments=[t])))
        return self.layers

    def _to_layer(self, i: int, lay):
        """lay = GLLayer 或 (rgb, alpha)（已經在畫布位置）或 None（空的）。"""
        tex, fbo = self._layer_fbos()[i]
        fbo.use()
        fbo.clear(0.0, 0.0, 0.0, 0.0)
        if lay is None:
            return
        if not isinstance(lay, GLLayer):
            rgb, al = lay[0], lay[1]
            lay = GLLayer(rgb, al, np.float64([[1, 0, 0], [0, 1, 0]]), 1.0, False, None, False)
        self.draw(lay, target=fbo)

    def transition(self, name: str, A, B, p: float, mode: str = "一般"):
        """在顯示卡上做轉場，結果直接疊到畫布（畫布要已經在顯示卡上）。A/B 同 _to_layer。"""
        import cv2
        kind = TRANS[name]
        self._to_layer(0, A)
        self._to_layer(1, B)
        p = max(0.0, min(1.0, p))
        e = p * p * (3 - 2 * p)
        W, H = self.W, self.H
        pr = self.tprog
        k2, dv, col = 0.0, (0.0, 0.0), 0.0
        zinv = np.eye(3)
        if kind == 1:
            col = 0.0 if name == "黑場過渡" else 1.0
            q = p * 2 if p < 0.5 else (p - 0.5) * 2
            q = max(0.0, min(1.0, q))
            k2 = q * q * (3 - 2 * q)
        elif kind == 2:
            k2 = max(0.0, 1 - abs(p - 0.5) * 4)
        elif kind == 3:
            dv = {"左滑入": (-W, 0), "右滑入": (W, 0), "上滑入": (0, -H), "下滑入": (0, H)}[name]
        elif kind == 4:
            dv = {"向左推": (-W, 0), "向右推": (W, 0), "向上推": (0, -H), "向下推": (0, H)}[name]
        elif kind == 16:
            col = 1.0 if p > 0.5 else 0.0
            k2 = max(0.0, 1 - abs(p - 0.5) * 5)
        elif kind == 15:
            m = np.asarray(mask_of(name, p, W, H), np.float32)
            if m.ndim == 2:
                m = np.repeat(m[:, :, None], 3, axis=2)
            m = np.ascontiguousarray(m)
            if self.mask_tex is None:
                self.mask_tex = self.ctx.texture((W, H), 3, dtype="f4")
                self.mask_tex.filter = (0x2600, 0x2600)
            self.mask_tex.write(m.tobytes(), alignment=4)
            self.mask_tex.use(6)
            pr["tm"].value = 6
        elif kind == 11:
            if name == "放大進入":
                z, ang = 0.3 + 0.7 * e, 0
            elif name == "縮小進入":
                z, ang = 1.8 - 0.8 * e, 0
            else:
                z, ang = 0.2 + 0.8 * e, (1 - e) * 180
            M = np.vstack([cv2.getRotationMatrix2D((W / 2, H / 2), ang, z), [0, 0, 1]])
            zinv = np.linalg.inv(M)
        pr["kind"].value = kind
        pr["size"].value = (float(W), float(H))
        pr["e"].value = float(e)
        pr["k2"].value = float(k2)
        pr["has_a"].value = 0 if A is None else 1
        pr["dvec"].value = (float(dv[0]), float(dv[1]))
        pr["zinv"].write(zinv.T.astype(np.float32).tobytes())
        pr["col"].value = float(col)
        pr["first_half"].value = 1 if p < 0.5 else 0
        bm, bs, bd = BLENDS.get(mode, BLENDS["一般"])
        pr["bmode"].value = bm
        xm = XBLENDS.get(mode, 0)
        pr["xmode"].value = xm
        (ta, _), (tb, _) = self.layers
        ta.use(2)
        tb.use(3)
        pr["ta"].value = 2
        pr["tb"].value = 3
        if xm:
            self._snap_base()
        self.fbo.use()
        self.ctx.viewport = (0, 0, W, H)
        if xm:
            self.ctx.disable(self._BLEND)
        else:
            self.ctx.enable(self._BLEND)
            self.ctx.blend_func = (bs, bd, 0, 1)
        self.tvao.render(mode=0x0005)
        self.ctx.enable(self._BLEND)
        self.stats["draw"] += 1
        self.stats["trans"] = self.stats.get("trans", 0) + 1

    # ---- v4.19 調整圖層：下面整個畫面一起調色，再用透明度疊回去
    def adjust(self, grade, opacity: float):
        self._snap_base()
        pr = self.prog
        pr["src_size"].value = (float(self.W), float(self.H))
        pr["minv"].write(np.eye(3, dtype=np.float32).tobytes())
        pr["opacity"].value = float(max(0.0, min(1.0, opacity)))
        pr["clamp_edge"].value = 1
        pr["bmode"].value = 0
        pr["xmode"].value = 0
        pr["grade"].value = 1
        pr["use_lut"].value = 1 if grade[0] is not None else 0
        pr["sat"].value = float(grade[1])
        pr["vig"].value = float(grade[2])
        if grade[0] is not None:
            self._lut_tex(grade[0]).use(1)
        l3 = grade[3] if len(grade) > 3 else None
        pr["use_lut3"].value = 1 if l3 is not None else 0
        if l3 is not None:
            t3, sh = self._lut3_tex(l3[0], l3[2])
            t3.use(4)
            pr["lut3_shift"].value = sh
            pr["lut3_amt"].value = l3[1]
        # 複本要當 tex（單元 0）讀；用 NEAREST 不要混到旁邊像素
        self.base_tex.use(0)
        pr["tex"].value = 0
        self.fbo.use()
        self.ctx.viewport = (0, 0, self.W, self.H)
        self.ctx.enable(self._BLEND)
        self.ctx.blend_func = (_SA, _OMSA, 0, 1)
        self.vao.render(mode=0x0005)
        self.stats["draw"] += 1
        self.stats["adjust"] = self.stats.get("adjust", 0) + 1

    def release(self):
        try:
            if getattr(self, "_yuv", None) is not None:
                for o in self._yuv[::-1]:
                    o.release()
                self._yuv = None
            if self.base_tex is not None:
                self.base_tex.release()
                self.base_tex = None
            if self.mask_tex is not None:
                self.mask_tex.release()
                self.mask_tex = None
            for v in self.texcache.values():
                v[2].release()
            self.texcache.clear()
            for t in self.lutcache.values():
                (t[0] if isinstance(t, tuple) else t).release()
            self.lutcache.clear()
            for t, f in self.layers:
                f.release()
                t.release()
            self.layers = []
            self.tvao.release()
            self.tprog.release()
            self.vao.release()
            self.vbo.release()
            self.prog.release()
            self.fbo.release()
            self.canvas_tex.release()
            self.ctx.release()
        except Exception:
            pass


def disabled() -> bool:
    return os.environ.get("AV_GL", "") == "0" or os.environ.get("AV_NO_GPU") == "1"


def available() -> bool:
    try:
        import moderngl  # noqa: F401
        return True
    except Exception:
        return False


def bench_and_check(W: int = 1920, H: int = 1080) -> dict:
    """同一張測試畫面：CPU（warpAffine＋疊合）和顯示卡各做幾次，比快慢、比畫面差多少。
    回傳 {"ok": 能不能用, "cpu_ms", "gpu_ms", "diff", "renderer"}。"""
    out = {"ok": False}
    if disabled() or not available():
        out["why"] = "沒有 OpenGL" if not available() else "設定不使用"
        return out
    import cv2
    from . import fx
    rng = np.random.default_rng(5)
    src = cv2.resize((rng.random((54, 96, 3)) * 255).astype(np.uint8), (3000, 2000), interpolation=cv2.INTER_CUBIC)
    base = np.full((H, W, 3), 30, np.uint8)
    Ms = []
    for k in range(4):
        s = 0.62 + 0.05 * k
        M = cv2.getRotationMatrix2D((1500, 1000), 3.0 * k, s)
        M[0, 2] += W / 2 - 1500
        M[1, 2] += H / 2 - 1000
        Ms.append(M)

    def cpu():
        cv_ = base.copy()
        for M in Ms:
            rgb = cv2.warpAffine(src, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
            a = cv2.warpAffine(np.full(src.shape[:2], 255, np.uint8), M, (W, H), flags=cv2.INTER_LINEAR,
                               borderMode=cv2.BORDER_CONSTANT)
            fx.composite(cv_, rgb, (a * 0.8).astype(np.uint8), "一般", 1.0)
        return cv_
    try:
        gc = GLCompositor(W, H)
    except Exception as ex:
        out["why"] = f"開不起 OpenGL：{type(ex).__name__}"
        return out
    try:
        out["renderer"] = gc.ctx.info.get("GL_RENDERER", "")

        def gpu():
            cv_ = base.copy()
            gc.to_gpu(cv_)
            for M in Ms:
                gc.draw(GLLayer(src, None, M, 0.8, False, "bench", False))
            gc.to_cpu(cv_)
            return cv_
        g0 = gpu()
        c0 = cpu()
        t = time.perf_counter()
        for _ in range(3):
            cpu()
        out["cpu_ms"] = round((time.perf_counter() - t) / 3 * 1000, 1)
        t = time.perf_counter()
        for _ in range(3):
            gpu()
        out["gpu_ms"] = round((time.perf_counter() - t) / 3 * 1000, 1)
        out["diff"] = round(float(np.abs(g0.astype(np.int16) - c0.astype(np.int16)).mean()), 2)
        # v4.18：調色、轉場也比一次（畫面一樣才用）
        small = cv2.resize(src, (W, H), interpolation=cv2.INTER_AREA)
        prm = {"brightness": 0.05, "contrast": 0.2, "saturation": 0.25, "temperature": 0.2, "tint": 0.0,
               "highlights": -0.1, "shadows": 0.15, "sharpen": 0.0, "blur": 0.0, "vignette": 0.4, "grain": 0.0,
               "pdenoise": 0.0, "special": None, "special_amount": 1.0}
        cg = base.copy()
        fx.composite(cg, fx.apply_color(small, prm), None, "一般", 1.0)
        gg = base.copy()
        gc.to_gpu(gg)
        gc.draw(GLLayer(small, None, np.float64([[1, 0, 0], [0, 1, 0]]), 1.0, True, "g", False, grade=grade_of(prm)))
        gc.to_cpu(gg)
        dg = float(np.abs(gg.astype(np.int16) - cg.astype(np.int16)).mean())
        Bl = (small[::-1].copy(), None)
        Al = (small, None)
        dt = 0.0
        for nm in ("淡入淡出", "向左推", "圓形展開", "放大進入", "黑場過渡"):
            ct = base.copy()
            r, a = fx.transition(nm, Al, Bl, 0.4, W, H)
            fx.composite(ct, r, a, "一般", 1.0)
            gt = base.copy()
            gc.to_gpu(gt)
            gc.transition(nm, Al, Bl, 0.4)
            gc.to_cpu(gt)
            dt = max(dt, float(np.abs(gt.astype(np.int16) - ct.astype(np.int16)).mean()))
        out["diff_grade"], out["diff_trans"] = round(dg, 2), round(dt, 2)
        # v4.22：顯示卡轉 YUV 給編碼器，也要跟 CPU 轉的一樣
        gc.to_gpu(ct)
        t = time.perf_counter()
        yg = np.frombuffer(gc.read_yuv(), np.uint8)
        out["yuv_ms"] = round((time.perf_counter() - t) * 1000, 1)
        yc = np.frombuffer(rgb_to_i420(ct), np.uint8)
        out["diff_yuv"] = round(float(np.abs(yg.astype(np.int16) - yc.astype(np.int16)).mean()), 3)
        out["yuv"] = out["diff_yuv"] < 0.5
        out["diff"] = max(out["diff"], out["diff_grade"], out["diff_trans"])
        soft = any(k in out["renderer"].lower() for k in ("llvmpipe", "softpipe", "swrast", "microsoft basic", "gdi generic"))
        out["soft"] = soft
        out["ok"] = out["diff"] < 2.0 and not soft and out["gpu_ms"] < out["cpu_ms"]
    except Exception as ex:
        out["why"] = f"{type(ex).__name__}: {ex}"[:120]
    finally:
        gc.release()
    return out
