"""Unit tests for upgraded article lint rules in script_lint.py."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

VIDEO_ENGINE_DIR = Path(__file__).resolve().parent.parent
if str(VIDEO_ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(VIDEO_ENGINE_DIR))

import script_lint  # noqa: E402

MINIMAL_PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR"
    b"\x00\x00\x03 \x00\x00\x01\xc2"  # 800x450
    b"\x08\x02\x00\x00\x00\x00\x00\x00\x00"
)


def _write_sample_article(root: Path, body: str) -> Path:
    img_dir = root / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    for i in range(1, 4):
        (img_dir / f"1700-0{i}-sample.png").write_bytes(MINIMAL_PNG)
    md_path = root / "article-1700.md"
    md_path.write_text(body, encoding="utf-8")
    return md_path


class TestArticleUpgradeLints(unittest.TestCase):
    def setUp(self) -> None:
        self.lexicon_dir = VIDEO_ENGINE_DIR / "lexicons" / "Sensitive-lexicon" / "Vocabulary"

    def test_rejects_banned_cliches_geek_module_and_over_80_char_paragraph(self) -> None:
        long_para = "拿几张反光的餐饮小票实测下来发现很多人在填写校验表的时候很容易忽略小数点与税额合计误差，这不仅会让月末对账变慢而且还容易在审批环节反复被打回重新核对甚至耽误报销周期整整好几天。"
        body = f"""# 月底贴票贴到眼花？用这 1 个公式 3 分钟核完 50 张单据

## 先看常见翻车现场

{long_para}

常见 AI 对话助手和主流大模型都能帮忙提取字段，有团队实测过，业内通常认为这样更快。

![示例图1](images/1700-01-sample.png)
▲ 实测对比记录

![示例图2](images/1700-02-sample.png)
▲ 核对路径示意

![示例图3](images/1700-03-sample.png)
▲ 避坑要点卡片

> 避坑提示：拿常见案例实测前先核对小数点。

## 极客进阶自查（可选）

可以用终端命令看下日志。

你平时对账最头疼哪一步？

#AI实用派 #办公提效 #表格公式 #避坑指南
"""
        with tempfile.TemporaryDirectory() as tmpdir:
            md_path = _write_sample_article(Path(tmpdir), body)
            result = script_lint.lint_article(md_path, self.lexicon_dir)
            errors_joined = "\n".join(result["errors"])
            self.assertEqual(result["verdict"], "FAIL")
            self.assertIn("dense_paragraph", errors_joined)
            self.assertIn("常见 AI 对话助手", errors_joined)
            self.assertIn("主流大模型", errors_joined)
            self.assertIn("有团队实测过", errors_joined)
            self.assertIn("业内通常认为", errors_joined)
            self.assertIn("no_geek_module", errors_joined)

    def test_warns_unverified_fuzzy_percent_and_missing_prompt_brackets(self) -> None:
        body = """# 手机录音转纪要总认错词？用这 2 步把准确率拉满

## 拿复盘录音实测一下

拿上周 1 小时的项目复盘录音试了一下，直接丢给手机里的 AI 助手整理，人名全错。

公开实测里提到识别率在 90%～96% 之间，但背景一吵还是很容易漏掉关键数字。

![示例图1](images/1700-01-sample.png)
▲ 输入输出微案例对比

![示例图2](images/1700-02-sample.png)
▲ 实操步骤路径

![示例图3](images/1700-03-sample.png)
▲ 避坑自查清单

## 直接抄作业的提示词

> 请帮我整理这段会议录音，输出重点和待办。

看看你的电脑连续运行几天了？

#AI实用派 #语音转文字 #办公提效 #效率工具
"""
        with tempfile.TemporaryDirectory() as tmpdir:
            md_path = _write_sample_article(Path(tmpdir), body)
            result = script_lint.lint_article(md_path, self.lexicon_dir)
            warnings_joined = "\n".join(result["warnings"])
            self.assertIn("unverified_percentage", warnings_joined)
            self.assertIn("prompt_placeholder_tip", warnings_joined)

    def test_clean_upgraded_article_passes(self) -> None:
        body = """# 报销单总对不上数？1 个表格公式加 3 步提示词搞定

## 拿餐饮小票实测一下

拿几张反光的餐饮小票试了一下，手机里的 AI 助手识别快，但偶尔会把小数点看串。

## 直接复制的校验公式与提示词

在表格校验列填入 `=IF(F2+G2=H2,"正常","异常")`，一秒就能标出算错的行。

> 请提取这张【单据类型】中的金额、税额和日期，缺项标“待核对”，不要自己猜。

![示例图1](images/1700-01-sample.png)
▲ 输入小票原图与输出字段对比

![示例图2](images/1700-02-sample.png)
▲ 表格公式校验流程

![示例图3](images/1700-03-sample.png)
▲ 常见反光折痕避坑清单

你平时贴票最怕遇到哪种奇葩单据？

#AI实用派 #表格公式 #报销技巧 #办公提效
"""
        with tempfile.TemporaryDirectory() as tmpdir:
            md_path = _write_sample_article(Path(tmpdir), body)
            result = script_lint.lint_article(md_path, self.lexicon_dir)
            self.assertEqual(result["errors"], [], f"Unexpected errors: {result['errors']}")

    def test_allows_two_to_five_images_and_rejects_flow_checklist_mutex(self) -> None:
        two_img_body = """# 弱信号手机总发烫？把这一步切一下省电一半

## 为什么一进电梯就发烫

手机信号满格时发射功率只有几毫瓦，进电梯弱网会拉到 **200 毫瓦，功耗暴涨几十倍**。

**弱信号下的持续搜网，才是手机发烫掉电的真正元凶。**

![核心原理对比图](images/1700-01-compare.png)
▲ 满格信号与弱网发射功率差异对比

## 一图看懂稳信号设置

进系统网络设置关闭不必要的 5G 独立搜网，切回稳定频段就能降温。

![一图流设置指南](images/1700-02-flow.png)
▲ 弱网降耗两步设置流程图

> 避坑提示：进出地下车库频繁断流时，先开十秒飞行模式再关，比重启手机更省事。

下次进电梯看到手机发烫，别再甩锅给电池老化了。

#数码避坑 #手机发烫 #信号原理 #用机技巧
"""
        with tempfile.TemporaryDirectory() as tmpdir:
            md_path = _write_sample_article(Path(tmpdir), two_img_body)
            img_dir = Path(tmpdir) / "images"
            (img_dir / "1700-01-compare.png").write_bytes(MINIMAL_PNG)
            (img_dir / "1700-02-flow.png").write_bytes(MINIMAL_PNG)
            result = script_lint.lint_article(md_path, self.lexicon_dir)
            self.assertEqual(result["errors"], [], f"Unexpected errors: {result['errors']}")
            warnings_joined = "\n".join(result["warnings"])
            self.assertNotIn("missing_closing_question", warnings_joined)
            self.assertNotIn("visual_pacing_bold", warnings_joined)
            self.assertNotIn("missing_data_reference", warnings_joined)

            # Adding a checklist image alongside a flow image must trigger mutex error
            (img_dir / "1700-03-checklist.png").write_bytes(MINIMAL_PNG)
            mutex_body = two_img_body.replace(
                "#数码避坑",
                "![自查清单](images/1700-03-checklist.png)\n▲ 额外自查清单\n\n#数码避坑",
            )
            md_path.write_text(mutex_body, encoding="utf-8")
            mutex_result = script_lint.lint_article(md_path, self.lexicon_dir)
            self.assertEqual(mutex_result["verdict"], "FAIL")
            self.assertIn("image_flow_checklist_mutex", "\n".join(mutex_result["errors"]))

    def test_novice_threshold_and_title_mismatch(self) -> None:
        bad_body = """# 群截图变日程？用这招 10 秒搞定全自动导入

## 三步导入手机日历

让手机里的 AI 助手生成代码，新建记事本后选所有文件，改文件后缀另存为 .ics，再调成 UTF-8 编码。

![输入输出实测对照](images/1700-01-compare.png)
▲ 群聊截图与日历事件对照

![步骤流程图](images/1700-02-flow.png)
▲ 导出与导入步骤流程图

> 提示词：提取【群截图】中的时间、地点和待办事项。

试试看吧。

#AI实用派 #日程管理 #效率工具 #手机技巧
"""
        with tempfile.TemporaryDirectory() as tmpdir:
            md_path = _write_sample_article(Path(tmpdir), bad_body)
            img_dir = Path(tmpdir) / "images"
            (img_dir / "1700-01-compare.png").write_bytes(MINIMAL_PNG)
            (img_dir / "1700-02-flow.png").write_bytes(MINIMAL_PNG)
            result = script_lint.lint_article(md_path, self.lexicon_dir)
            errs = "\n".join(result["errors"])
            self.assertEqual(result["verdict"], "FAIL")
            self.assertIn("title_threshold_mismatch", errs)
            self.assertIn("novice_threshold_unsplit", errs)

            split_body = """# 群截图变日程？手机零代码记法与电脑批量导入对照

## 手机直接能用的极简版

**截图发给手机里的 AI 助手整理时间地点**，再复制到自带日历，**不用碰任何代码或文件格式**。

## 电脑进阶版

电脑端若要批量导入，再生成文本并另存为 .ics 后缀（UTF-8 编码）拖进桌面日历。

![输入输出实测对照](images/1700-01-compare.png)
▲ 群聊截图与日历事件对照

![步骤流程图](images/1700-02-flow.png)
▲ 极简版与进阶版导入流程

> 提示词：提取【群截图】中的时间、地点和待办事项。

平时一两条群通知直接用手机极简版更快，批量排期再上电脑。

#AI实用派 #日程管理 #效率工具 #手机技巧
"""
            md_path.write_text(split_body, encoding="utf-8")
            split_result = script_lint.lint_article(md_path, self.lexicon_dir)
            self.assertEqual(split_result["errors"], [], f"Unexpected errors: {split_result['errors']}")

    def test_warns_missing_data_reference_and_low_bold_conclusions(self) -> None:
        flat_body = """# 手机信号差为什么掉电快？看懂这一个指标就够了

## 弱网下的发射功率

手机在电梯里会把发射功率拉到 200 毫瓦，天线一直处于高负荷工作状态。

## 怎么减少后台空耗

在系统网络设置里关掉不必要的自动切网，能减少反复搜网带来的发热。

![原理对比](images/1700-01-sample.png)
▲ 强弱信号对比

![设置步骤](images/1700-02-sample.png)
▲ 省电设置路径

> 避坑提醒：地下室信号极弱时，临时切一下飞行模式重连更稳。

这下看懂为什么进电梯手机就烫手了。

#数码冷知识 #手机省电 #弱网发热 #用机避坑
"""
        with tempfile.TemporaryDirectory() as tmpdir:
            md_path = _write_sample_article(Path(tmpdir), flat_body)
            result = script_lint.lint_article(md_path, self.lexicon_dir)
            self.assertEqual(result["errors"], [])
            warns = "\n".join(result["warnings"])
            self.assertIn("missing_data_reference", warns)
            self.assertIn("visual_pacing_bold", warns)
            self.assertNotIn("missing_closing_question", warns)

    def test_allows_rich_long_article_up_to_2200_chars_with_six_images(self) -> None:
        para = "把不同场景下的手机待机功耗摊开对比，你会发现满格信号只有几毫瓦，而一进地下车库发射功率会瞬间拉满到几百毫瓦。"
        # Build ~1700 clean CJK chars across multiple short <= 80 char paragraphs
        paragraphs = "\n\n".join(para for _ in range(32))
        body = f"""# 手机一进车库就掉电？用这 6 张图看清后台功耗真相

## 先看不同信号下的实测差距

**弱信号下的持续搜网，才是手机发烫掉电的真正元凶。**

{paragraphs}

**改用双卡主副切换和临时飞行模式，比关后台省电有效得多。**

![封面实景](images/1700-01-sample.png)
▲ 地下车库低信号测试场景

![各场景功耗对比柱状图](images/1700-02-sample.png)
▲ 满格与弱网发射功率柱状对比

![功率随信号衰减变化趋势](images/1700-03-sample.png)
▲ 信号下降时发射功耗飙升曲线

![双卡待机发热实拍](images/1700-04-sample.png)
▲ 连续搜网二十分钟后的机身温度

![原理对比图](images/1700-05-sample.png)
▲ 正常待机与频繁切基站原理差异

![两步稳网流程图](images/1700-06-sample.png)
▲ 进出地库稳网降耗两步操作

> 避坑提示：进地库前如果不用导航，切十秒飞行模式重连最省电。

你平时进电梯或者地库时手机掉电快吗？

#数码避坑 #手机省电 #信号原理 #用机技巧
"""
        with tempfile.TemporaryDirectory() as tmpdir:
            md_path = _write_sample_article(Path(tmpdir), body)
            img_dir = Path(tmpdir) / "images"
            for i in range(4, 7):
                (img_dir / f"1700-0{i}-sample.png").write_bytes(MINIMAL_PNG)
            result = script_lint.lint_article(md_path, self.lexicon_dir)
            self.assertEqual(result["errors"], [], f"Unexpected errors: {result['errors']}")
            self.assertEqual(result["metrics"]["images"], 6)
            self.assertGreater(result["metrics"]["chars_no_punct"], 1500)
            self.assertLessEqual(result["metrics"]["chars_no_punct"], 2200)


if __name__ == "__main__":
    unittest.main()
