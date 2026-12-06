"""產生 docs/VOCAB.md：專案檔裡可以用的所有名稱（轉場、特效、濾鏡、運鏡、文字樣式、字卡、元素、音效、範本…）。
Claude 做專案檔前先看這份，名稱打錯 App 會當成「無」。用法：python tools/dump_vocab.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    from studio import fx, text, cards, elements, stickers, sfx, speed, tpl2, ai3d, textanim, color, signature, scenes, hot
    from studio.model import Clip
    out = ["# 影音工坊 名稱表（自動產生，不要手改）", ""]

    def sec(title, names, note=""):
        names = [n for n in names if n and n != "無"]
        out.append(f"## {title}（{len(names)}）")
        if note:
            out.append(note)
        out.append("、".join(names))
        out.append("")

    sec("轉場 Clip.trans", fx.TRANSITIONS)
    sec("濾鏡 Clip.filter", fx.FILTERS)
    sec("特效 Clip.effect", fx.EFFECTS)
    sec("動態 Clip.motion", fx.MOTIONS)
    sec("進場動畫 Clip.anim_in", fx.CLIP_ANIMS_IN)
    sec("出場動畫 Clip.anim_out", fx.CLIP_ANIMS_OUT)
    sec("混合模式 Clip.blend", fx.BLENDS)
    sec("遮罩 Clip.mask", fx.MASKS)
    sec("文字樣式 Clip.text_style（kind=text）", text.TEXT_STYLES)
    sec("文字進場 Clip.text_in", textanim.ALL_IN)
    sec("文字出場 Clip.text_out", textanim.ALL_OUT)
    sec("文字循環 Clip.text_loop", textanim.ALL_LOOP)
    sec("字卡 Clip.card（kind=card，text 一行一個欄位）", cards.names())
    sec("元素 Clip.elem（kind=element）", elements.names())
    sec("貼圖 Clip.sticker（kind=sticker）", list(stickers.STICKERS))
    sec("音效（kind=audio，path 用 sfx.path(名稱)）", sfx.names())
    sec("速度曲線 Clip.curve_name", speed.PRESETS)
    sec("LUT Clip.lut", color.BUILTIN_LUTS)
    sec("AI 3D 照片 Clip.photo3d", ai3d.PHOTO3D)
    sec("AI 人物特效 Clip.person_fx", ai3d.PERSON_FX)
    sec("招牌鏡頭 Clip.sig（v3.0）", signature.NAMES)
    sec("爆款場景 Clip.scene（v3.2，scene_media 放素材清單、scene_text 用 | 分段、scene_beat 一拍秒數）",
        [f"{n}（{v[0]} 張；{v[2]}；預設字：{v[1] or '無'}）" for n, v in scenes.SCENES.items()])
    sec("爆款範本（v3.2，tools/claude_build.py --template 也能用）",
        [f"{n}【{t['cat']}】{t['desc']}" for n, t in hot.HOT.items()])
    sec("專業範本（一鍵成片）", [n for n, t in tpl2.PRO.items() if not t.get("hot")])
    out.append("## Clip 欄位")
    for f in Clip.__dataclass_fields__.values():
        out.append(f"- `{f.name}`")
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "VOCAB.md")
    open(p, "w", encoding="utf-8").write("\n".join(out) + "\n")
    print("寫好", p)


if __name__ == "__main__":
    main()
