import os
import re
from itertools import combinations, permutations

from kivy.app import App
from kivy.clock import Clock, mainthread
from kivy.core.clipboard import Clipboard
from kivy.core.window import Window
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.checkbox import CheckBox
from kivy.uix.filechooser import FileChooserListView
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.spinner import Spinner
from kivy.uix.textinput import TextInput
from kivy.utils import platform

# Android 输入改用系统原生 EditText/AlertDialog，彻底绕开 Kivy TextInput 的触摸/焦点链路。
if platform == "android":
    from android.runnable import run_on_ui_thread
    from jnius import PythonJavaClass, java_method

    class _DialogClickListener(PythonJavaClass):
        __javainterfaces__ = ["android/content/DialogInterface$OnClickListener"]
        __javacontext__ = "app"

        def __init__(self, callback):
            super().__init__()
            self.callback = callback

        @java_method("(Landroid/content/DialogInterface;I)V")
        def onClick(self, dialog, which):
            if self.callback:
                self.callback()

    class _ViewClickListener(PythonJavaClass):
        __javainterfaces__ = ["android/view/View$OnClickListener"]
        __javacontext__ = "app"

        def __init__(self, callback):
            super().__init__()
            self.callback = callback

        @java_method("(Landroid/view/View;)V")
        def onClick(self, view):
            if self.callback:
                self.callback()
else:
    def run_on_ui_thread(func):
        return func

ALL_NUMBERS = [f"{i:03d}" for i in range(1000)]
SIZE_SHAPES = ["大大大", "大大小", "大小大", "大小小", "小大大", "小大小", "小小大", "小小小"]
PARITY_SHAPES = ["奇奇奇", "奇奇偶", "奇偶奇", "奇偶偶", "偶奇奇", "偶奇偶", "偶偶奇", "偶偶偶"]
POSITION_MAP = {"百十": [0, 1], "百个": [0, 2], "十个": [1, 2]}


def find_chinese_font():
    """优先使用项目内置中文字体；没有时自动使用 Android 系统中文字体。"""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(base_dir, "fonts", "chinese.ttf"),
        os.path.join(base_dir, "fonts", "chinese.otf"),
        "/system/fonts/NotoSansCJK-Regular.ttc",
        "/system/fonts/NotoSansCJKsc-Regular.otf",
        "/system/fonts/NotoSansSC-Regular.otf",
        "/system/fonts/DroidSansFallback.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            return path

    # 不同品牌 Android 的字体文件名可能略有差异，继续自动扫描。
    system_font_dir = "/system/fonts"
    if os.path.isdir(system_font_dir):
        try:
            names = os.listdir(system_font_dir)
            priority = ("NotoSansCJK", "NotoSansSC", "DroidSansFallback", "NotoSerifCJK")
            for key in priority:
                for name in names:
                    low = name.lower()
                    if key.lower() in low and low.endswith((".ttf", ".otf", ".ttc")):
                        return os.path.join(system_font_dir, name)
        except Exception:
            pass

    return "Roboto"


CHINESE_FONT = find_chinese_font()

# 给整个 Kivy 界面统一指定中文字体：标题、按钮、下拉框、输入框、弹窗等都会生效。
if CHINESE_FONT != "Roboto":
    _font = CHINESE_FONT.replace("\\", "/")
    Builder.load_string(f"""
<Label>:
    font_name: "{_font}"
<Button>:
    font_name: "{_font}"
<Spinner>:
    font_name: "{_font}"
<TextInput>:
    font_name: "{_font}"
<Popup>:
    title_font: "{_font}"
""")


# Android上保持Kivy默认软键盘模式。
# 不使用 below_target，避免视口平移后视觉位置与触摸坐标短暂不同步。
if platform == "android":
    try:
        Window.softinput_mode = ""
    except Exception:
        pass


class MobileTextInput(TextInput):
    """手机输入框：只扩大可点击区域，不改写Kivy原生触摸与焦点事件。"""

    def __init__(self, **kwargs):
        kwargs.setdefault("font_size", "18sp")
        kwargs.setdefault("padding", [dp(12), dp(12), dp(12), dp(12)])
        kwargs.setdefault("cursor_width", dp(2))
        kwargs.setdefault("write_tab", False)
        kwargs.setdefault("use_bubble", False)
        kwargs.setdefault("use_handles", False)
        super().__init__(**kwargs)


MODES = [
    "口径1取号",
    "形态取号",
    "口径1双条件全量交集",
    "口径1交集后数字形态轨",
    "交集 / 不交集",
    "A分别与多个文件交集",
    "合并去重",
    "形态筛选",
    "二同 / 三同 / 三不同",
    "两位组合命中筛选（按附件）",
    "两位组合命中筛选（000-999）",
    "数字包含 / 去除筛选",
    "三至八位拆两位组合",
    "半顺以上筛选",
    "多附件频次统计",
    "百十个定位取号",
    "百个/百十/十个频次统计",
    "组选拆成直选",
    "三位组合五条件分析",
    "口径1单项形态取号",
]


def parse_numbers(text):
    return sorted(set(re.findall(r"(?<!\d)\d{3}(?!\d)", text or "")))


def format_txt(nums):
    nums = sorted(set(nums))
    return "\n".join(" ".join(nums[i:i + 10]) for i in range(0, len(nums), 10))



def section_text(title, nums):
    nums = sorted(set(nums))
    body = format_txt(nums) if nums else "（无）"
    return f"【{title}】{len(nums)} 注\n{body}"

def pair_section_text(title, pairs):
    pairs = sorted(set(pairs))
    body = "\n".join(" ".join(pairs[i:i+10]) for i in range(0, len(pairs), 10)) if pairs else "（无）"
    return f"【{title}】{len(pairs)}组\n{body}"


def parse_position_specs(text):
    """
    解析“百十个定位”条件。

    支持标准形式：百379十02468个034
    也允许空格、斜杠和行尾附加文字，例如：百379十02468个034/679各打1米。
    斜杠仅作为同一位置的数字分隔，最终按数字集合去重。
    返回 [(canonical, hundreds, tens, ones), ...]。
    """
    specs = []
    pattern = re.compile(r"百\s*([0-9/／]+)\s*十\s*([0-9/／]+)\s*个\s*([0-9/／]+)")

    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        for m in pattern.finditer(line):
            groups = []
            valid = True
            for raw in m.groups():
                digits = sorted(set(re.findall(r"\d", raw)))
                if not digits:
                    valid = False
                    break
                groups.append(digits)
            if not valid:
                continue
            h, t, o = groups
            canonical = f"百{''.join(h)}十{''.join(t)}个{''.join(o)}"
            specs.append((canonical, h, t, o))
    return specs


def position_spec_numbers(hundreds, tens, ones):
    """按百/十/个三个数字集合生成三位组合，自动升序去重。"""
    return sorted({h + t + o for h in hundreds for t in tens for o in ones})


def size_shape(num):
    return "".join("大" if int(d) >= 5 else "小" for d in num)


def parity_shape(num):
    return "".join("奇" if int(d) % 2 else "偶" for d in num)


def repeat_type(num):
    n = len(set(num))
    return "三不同" if n == 3 else ("二同" if n == 2 else "三同")


def allowed_shapes(mother_shape, position_name, all_shapes):
    # 未选择该维度时不对该维度施加筛选。
    if not position_name:
        return list(all_shapes)
    # 保留原逻辑，供已经核对无误的其他功能继续使用。
    pos = POSITION_MAP[position_name]
    return [s for s in all_shapes if not all(s[p] == mother_shape[p] for p in pos)]


def allowed_shapes_normal(mother_shape, position_name, all_shapes):
    """口径1正常取号：未选维度时全放行；已选时排除指定两位均为相反属性的形态。"""
    if not position_name:
        return list(all_shapes)
    pos = POSITION_MAP[position_name]
    opposite = {"大": "小", "小": "大", "奇": "偶", "偶": "奇"}
    target = {p: opposite[mother_shape[p]] for p in pos}
    return [s for s in all_shapes if not all(s[p] == target[p] for p in pos)]


def normalize_rule_text(text):
    text = (text or "").strip()
    for ch in [" ", "+", "/", "／", "，", ",", "；", ";", "：", ":"]:
        text = text.replace(ch, "")
    return text


def parse_koujing1(text):
    """解析口径1条件。大小、奇偶可独立选择，也可选择不同取位。"""
    text = normalize_rule_text(text)
    m = re.match(r"^(\d{3})(.*)$", text)
    if not m:
        return None, "格式无法识别"
    mother, rule = m.group(1), m.group(2)

    # 兼容旧格式：818百个 表示大小百个 + 奇偶百个。
    if rule in POSITION_MAP:
        return {"mother": mother, "size_pos": rule, "parity_pos": rule, "display_rule": rule}, None

    # 新格式允许只选大小、只选奇偶，或两者各选一个位置。
    # 大小/奇偶字段顺序不限，例如：大小百个奇偶十个。
    size_match = re.search(r"大小(百十|百个|十个)", rule)
    parity_match = re.search(r"奇偶(百十|百个|十个)", rule)
    residue = re.sub(r"大小(百十|百个|十个)|奇偶(百十|百个|十个)", "", rule)
    if not residue and (size_match or parity_match):
        size_pos = size_match.group(1) if size_match else None
        parity_pos = parity_match.group(1) if parity_match else None
        # 同位置双条件继续压缩成旧格式，确保旧数据兼容。
        if size_pos and parity_pos and size_pos == parity_pos:
            display_rule = size_pos
        else:
            display_rule = (f"大小{size_pos}" if size_pos else "") + (f"奇偶{parity_pos}" if parity_pos else "")
        return {
            "mother": mother,
            "size_pos": size_pos,
            "parity_pos": parity_pos,
            "display_rule": display_rule,
        }, None

    return None, "取位无法识别，例如：818大小百个、818奇偶十个 或 818大小百个奇偶十个"


def run_koujing1(mother, size_pos, parity_pos):
    ms, mp = size_shape(mother), parity_shape(mother)
    asize = allowed_shapes(ms, size_pos, SIZE_SHAPES)
    apar = allowed_shapes(mp, parity_pos, PARITY_SHAPES)
    full = [n for n in ALL_NUMBERS if size_shape(n) in asize and parity_shape(n) in apar]
    same23 = [n for n in full if repeat_type(n) != "三不同"]
    different = [n for n in full if repeat_type(n) == "三不同"]
    return {
        "mother_size": ms,
        "mother_parity": mp,
        "allowed_size": asize,
        "allowed_parity": apar,
        "full": sorted(full),
        "same23": sorted(same23),
        "different": sorted(different),
    }


def run_koujing1_normal(mother, size_pos, parity_pos):
    """仅用于“口径1取号”菜单的正常取号逻辑。"""
    ms, mp = size_shape(mother), parity_shape(mother)
    asize = allowed_shapes_normal(ms, size_pos, SIZE_SHAPES)
    apar = allowed_shapes_normal(mp, parity_pos, PARITY_SHAPES)
    full = [n for n in ALL_NUMBERS if size_shape(n) in asize and parity_shape(n) in apar]
    same23 = [n for n in full if repeat_type(n) != "三不同"]
    different = [n for n in full if repeat_type(n) == "三不同"]
    return {
        "mother_size": ms,
        "mother_parity": mp,
        "allowed_size": asize,
        "allowed_parity": apar,
        "full": sorted(full),
        "same23": sorted(same23),
        "different": sorted(different),
    }


def parse_digit_track(text):
    s = (text or "").replace("数字", "").replace(" ", "")
    out = []
    for c in s:
        if c.isdigit() and c not in out:
            out.append(c)
    return out


def run_digit_track(base_nums, target_digits):
    buckets = {}
    for num in base_nums:
        c = sum(1 for d in target_digits if d not in num)
        buckets.setdefault(c, []).append(num)
    bc = sorted(set(buckets.get(2, [])) | set(buckets.get(3, [])))
    return buckets, bc


def classify_shape_token(token):
    if token in SIZE_SHAPES:
        return "size"
    if token in PARITY_SHAPES:
        return "parity"
    return None


def run_shape_track(base_nums, shape_tokens):
    valid = [(t, classify_shape_token(t)) for t in shape_tokens if classify_shape_token(t)]
    counts = {n: 0 for n in base_nums}
    for token, kind in valid:
        for n in base_nums:
            matched = (size_shape(n) == token) if kind == "size" else (parity_shape(n) == token)
            if not matched:
                counts[n] += 1
    buckets = {}
    for n, c in counts.items():
        buckets.setdefault(c, []).append(n)
    cd = sorted(set(buckets.get(3, [])) | set(buckets.get(4, [])))
    return valid, buckets, cd


def canonical_pair(pair):
    return "".join(sorted(pair)) if len(pair) == 2 and pair.isdigit() else None


def parse_pair_conditions(text):
    return {canonical_pair(p) for p in re.findall(r"(?<!\d)\d{2}(?!\d)", text or "") if canonical_pair(p)}


def pair_hit_count(num, pair_set):
    a, b, c = num
    pairs = [canonical_pair(a + b), canonical_pair(a + c), canonical_pair(b + c)]
    return sum(1 for p in pairs if p in pair_set)


def run_pair_filter(base_nums, pair_set, mode):
    """按三位号码中的百十、百个、十个三组数字对统计命中次数。"""
    selected, rejected = [], []
    for n in base_nums:
        h = pair_hit_count(n, pair_set)
        if mode == "至少1对命中":
            ok = h >= 1
        elif mode == "两对命中（至少2对）":
            ok = h >= 2
        elif mode == "恰好两对命中":
            ok = h == 2
        else:  # 三对全命中，保持原有默认行为
            ok = h == 3
        (selected if ok else rejected).append(n)
    return sorted(selected), sorted(rejected)


def split_to_pairs(token):
    token = (token or "").strip()
    if not (token.isdigit() and 3 <= len(token) <= 8):
        return []
    pairs = set()
    for i, j in combinations(range(len(token)), 2):
        pairs.add(canonical_pair(token[i] + token[j]))
    return sorted(pairs)


def parse_split_inputs(text):
    return re.findall(r"(?<!\d)\d{3,8}(?!\d)", text or "")


def sequence_type(num):
    d = sorted(int(x) for x in num)
    if len(set(d)) != 3:
        return "非半顺"
    if d[1] - d[0] == 1 and d[2] - d[1] == 1:
        return "全顺"
    if d[1] - d[0] == 1 or d[2] - d[1] == 1:
        return "半顺"
    return "非半顺"


def run_three_position_frequency(mother):
    """按口径1正常规则分别生成百个/百十/十个三组，再按跨组出现次数统计。"""
    if not re.fullmatch(r"[0-9]{3}", mother or ""):
        raise ValueError("母号必须是3位数字（可包含前导0）。")

    position_sets = {}
    frequency = {n: 0 for n in ALL_NUMBERS}
    for position_name in ("百个", "百十", "十个"):
        selected = sorted(set(run_koujing1_normal(mother, position_name, position_name)["full"]))
        if any(n not in frequency for n in selected):
            raise ValueError(f"{position_name}生成了全集之外的组合。")
        position_sets[position_name] = selected
        for number in selected:
            frequency[number] += 1

    # 三组频次只能是0、1、2、3；每个频次桶互斥且覆盖000-999全集。
    buckets = {
        k: sorted(n for n, count in frequency.items() if count == k)
        for k in range(4)
    }
    if sum(len(buckets[k]) for k in range(4)) != len(ALL_NUMBERS):
        raise ValueError("出现0/1/2/3次频次桶未覆盖000-999全集。")

    union_count = sum(len(buckets[k]) for k in (1, 2, 3))
    weighted_total = sum(k * len(buckets[k]) for k in (1, 2, 3))
    generated_total = sum(len(numbers) for numbers in position_sets.values())
    if weighted_total != generated_total:
        raise ValueError("频次加权闭环失败：各频次加权总量不等于三组生成注数合计。")
    if union_count != len(set().union(*(set(v) for v in position_sets.values()))):
        raise ValueError("频次桶并集闭环失败。")

    return {
        "mother": mother,
        "position_sets": position_sets,
        "frequency": frequency,
        "buckets": buckets,
        "union_count": union_count,
        "weighted_total": weighted_total,
        "generated_total": generated_total,
    }


class InlineEditorProxy:
    """
    用主界面内嵌编辑页替代 Kivy Popup。

    这样“点击设置”不再打开 ModalView/Popup，避免部分 Android/三星设备
    上 Popup 打开迟钝、需要多次点击才看见反应的问题。
    """

    def __init__(self, owner, title, content):
        self.owner = owner
        self.title = title
        self.content = content

    def open(self):
        self.owner._show_inline_editor(self.title, self.content)

    def dismiss(self):
        self.owner._hide_inline_editor()


class NumberAnalysisRoot(BoxLayout):

    def __init__(self, **kwargs):
        super().__init__(orientation="vertical", spacing=dp(6), padding=dp(6), **kwargs)

        # -------------------------
        # 数据状态
        # -------------------------
        self.loaded_files = []
        self.file_A = None
        self.file_B = None
        self.file_single = None
        self.file_others = []
        self._append_uri_keys = set()
        self._picker_target = "single"
        self._android_tree_uri = None
        self.current_exports = {}
        self.current_view_name = None
        self._native_dialog_refs = None
        self._editor_open_pending = False
        self._pending_editor_index = None

        # 这三个 TextInput 只作为“数据容器”，不直接参与触摸输入。
        # 所有业务输入都改为“纯按钮选择/数字键盘/剪贴板导入”，
        # 避开 Android/Kivy/输入法的焦点链路。
        self.input1 = MobileTextInput(multiline=True)
        self.input2 = MobileTextInput(multiline=True)
        self.input3 = MobileTextInput(multiline=True)
        self._input_widgets = [self.input1, self.input2, self.input3]
        self._input_hints = ["", "", ""]
        self._input_titles = ["输入1", "输入2", "输入3"]

        # -------------------------
        # 标题 + 功能选择
        # -------------------------
        self.add_widget(Label(
            text="数字分析工具（离线版）",
            size_hint_y=None,
            height=dp(34),
            font_size="19sp"
        ))

        self.mode = Spinner(
            text=MODES[0],
            values=MODES,
            size_hint_y=None,
            height=dp(58),
            font_size="16sp"
        )
        self.mode.bind(text=self.on_mode_change)
        self.add_widget(self.mode)

        self.instructions = Label(
            text="",
            size_hint_y=None,
            height=dp(46),
            halign="left",
            valign="middle",
            font_size="13sp"
        )
        self.instructions.bind(
            size=lambda inst, val: setattr(inst, "text_size", (val[0], None))
        )
        self.add_widget(self.instructions)

        # -------------------------
        # 手机专用输入区：主界面只放“大按钮”
        # -------------------------
        self.input_buttons = []
        for i in range(3):
            btn = Button(
                text=f"点击设置{i+1}",
                size_hint_y=None,
                height=dp(60),
                font_size="15sp",
                halign="left",
                valign="middle"
            )
            btn.bind(
                size=lambda inst, val: setattr(inst, "text_size", (max(dp(10), val[0]-dp(18)), None))
            )
            # 设置按钮与“开始分析”统一使用 on_release。
            # 关键点：触摸事件回调里不立刻删除/重建当前界面，
            # 只排队到下一帧再切换，避免 Android/Kivy 在同一次触摸分发中
            # 改变控件树导致点击迟钝或需要多次点击。
            btn.bind(
                on_release=lambda _btn, idx=i: self._queue_input_editor(idx)
            )
            self.input_buttons.append(btn)
            self.add_widget(btn)

        # -------------------------
        # 附件区
        # -------------------------
        self.file_row = BoxLayout(
            orientation="vertical",
            size_hint_y=None,
            height=dp(116),
            spacing=dp(6)
        )

        self.file_button_row = BoxLayout(
            size_hint_y=None,
            height=dp(56),
            spacing=dp(6)
        )
        self.file_row.add_widget(self.file_button_row)

        self.files_label = Label(
            text="未选择附件",
            halign="left",
            valign="middle",
            size_hint_y=None,
            height=dp(54),
            font_size="14sp"
        )
        self.files_label.bind(
            size=lambda inst, val: setattr(inst, "text_size", (val[0], val[1]))
        )
        self.file_row.add_widget(self.files_label)
        self.add_widget(self.file_row)

        # -------------------------
        # 分析 / 清空
        # -------------------------
        action_row = BoxLayout(size_hint_y=None, height=dp(58), spacing=dp(6))
        brun = Button(text="开始分析", font_size="16sp")
        brun.bind(on_release=self.run_analysis)
        bclear = Button(text="清空", font_size="16sp")
        bclear.bind(on_release=self.clear_all)
        action_row.add_widget(brun)
        action_row.add_widget(bclear)
        self.add_widget(action_row)

        # -------------------------
        # 摘要 + 结果
        # -------------------------
        self.summary = TextInput(
            readonly=True,
            multiline=True,
            is_focusable=False,
            size_hint_y=None,
            height=dp(88),
            hint_text="分析摘要",
            font_size="14sp"
        )
        self.add_widget(self.summary)

        self.result_selector = Spinner(
            text="选择查看结果",
            values=(),
            size_hint_y=None,
            height=dp(56),
            font_size="15sp"
        )
        self.result_selector.bind(text=self.on_result_selected)
        self.add_widget(self.result_selector)

        self.result = TextInput(
            readonly=True,
            multiline=True,
            is_focusable=False,
            size_hint_y=1,
            hint_text="分析后这里直接显示完整组合，10注一行",
            font_size="15sp"
        )
        self.add_widget(self.result)

        # -------------------------
        # 复制 / 保存
        # -------------------------
        copy_row = BoxLayout(size_hint_y=None, height=dp(58), spacing=dp(6))
        bcopy = Button(text="复制当前结果", font_size="15sp")
        bcopy.bind(on_release=self.copy_current_result)
        bcopyall = Button(text="复制全部结果", font_size="15sp")
        bcopyall.bind(on_release=self.copy_all_results)
        copy_row.add_widget(bcopy)
        copy_row.add_widget(bcopyall)
        self.add_widget(copy_row)

        save_row = BoxLayout(size_hint_y=None, height=dp(58), spacing=dp(6))
        bcurrent = Button(text="保存当前到下载", font_size="15sp")
        bcurrent.bind(on_release=self.export_current_to_download)
        ball = Button(text="保存全部到下载", font_size="15sp")
        ball.bind(on_release=self.export_results_to_download)
        save_row.add_widget(bcurrent)
        save_row.add_widget(ball)
        self.add_widget(save_row)

        self.on_mode_change(self.mode, self.mode.text)
        self._install_inline_editor_shell()



    def _install_inline_editor_shell(self):
        """把原主界面包成一个面板，以便设置时整页切换，不使用 Popup。"""
        original_children = list(reversed(self.children))
        for child in original_children:
            self.remove_widget(child)

        self.main_panel = BoxLayout(
            orientation="vertical",
            spacing=dp(6),
            padding=dp(6)
        )
        for child in original_children:
            self.main_panel.add_widget(child)

        # 外层只负责在“主界面 / 编辑界面”之间切换。
        self.padding = [0, 0, 0, 0]
        self.spacing = 0
        self._inline_editor_screen = None
        self.add_widget(self.main_panel)

    def _show_inline_editor(self, title, body):
        """显示整页内嵌编辑器；不创建 Kivy Popup/ModalView。"""
        if self._inline_editor_screen is not None:
            try:
                if self._inline_editor_screen.parent is self:
                    self.remove_widget(self._inline_editor_screen)
            except Exception:
                pass

        if getattr(self, "main_panel", None) is not None and self.main_panel.parent is self:
            self.remove_widget(self.main_panel)

        screen = BoxLayout(
            orientation="vertical",
            spacing=dp(6),
            padding=dp(6)
        )

        top = BoxLayout(size_hint_y=None, height=dp(54), spacing=dp(6))
        back = Button(text="返回", size_hint_x=0.28, font_size="16sp")
        title_label = Label(
            text=title,
            halign="left",
            valign="middle",
            font_size="17sp"
        )
        title_label.bind(
            size=lambda inst, val: setattr(
                inst, "text_size", (max(dp(10), val[0] - dp(6)), None)
            )
        )
        back.bind(on_release=lambda *_: self._hide_inline_editor())
        top.add_widget(back)
        top.add_widget(title_label)
        screen.add_widget(top)

        # 编辑器主体直接占据剩余屏幕，不经过 Popup / ScrollView。
        try:
            if body.parent is not None:
                body.parent.remove_widget(body)
        except Exception:
            pass
        body.size_hint = (1, 1)
        screen.add_widget(body)

        self._inline_editor_screen = screen
        self.add_widget(screen)

    def _hide_inline_editor(self):
        """退出整页编辑器并回到主界面。"""
        if self._inline_editor_screen is not None:
            try:
                if self._inline_editor_screen.parent is self:
                    self.remove_widget(self._inline_editor_screen)
            except Exception:
                pass
            self._inline_editor_screen = None

        if getattr(self, "main_panel", None) is not None and self.main_panel.parent is None:
            self.add_widget(self.main_panel)

    def _unfocus_inputs(self, *_):
        """主界面不再直接放可编辑 TextInput；这里只负责关闭残余键盘焦点。"""
        for widget in self._input_widgets:
            try:
                widget.focus = False
            except Exception:
                pass


    def _mode_input_titles(self, mode):
        titles = {
            "口径1取号": ["口径1条件"],
            "形态取号": ["大小形态 / 奇偶形态（同时选择取交集）"],
            "口径1双条件全量交集": ["A条件", "B条件"],
            "口径1交集后数字形态轨": ["数字轨 + 4个形态轨"],
            "形态筛选": ["要去掉的大小形态", "要去掉的奇偶形态"],
            "两位组合命中筛选（按附件）": ["两位组合", "命中模式"],
            "两位组合命中筛选（000-999）": ["两位组合", "命中模式"],
            "数字包含 / 去除筛选": ["目标数字", "筛选模式"],
            "三至八位拆两位组合": ["3-8位数字"],
            "百十个定位取号": ["百十个定位条件"],
            "百个/百十/十个频次统计": ["三位母号"],
            "组选拆成直选": ["三位组选号码"],
            "三位组合五条件分析": ["三位组合"],
            "口径1单项形态取号": ["单项形态条件"],
        }
        vals = titles.get(mode, [])
        vals = vals + [f"输入{i+1}" for i in range(len(vals), 3)]
        return vals[:3]

    def _short_preview(self, text, max_len=38):
        clean = " ".join((text or "").split())
        if not clean:
            return ""
        if len(clean) <= max_len:
            return clean
        return clean[:max_len] + "…"

    def _update_input_buttons(self):
        for i, btn in enumerate(self.input_buttons):
            if btn.height <= 0:
                continue
            title = self._input_titles[i]
            value = self._short_preview(self._input_widgets[i].text)
            if value:
                btn.text = f"{title}：{value}\n（点击修改）"
            else:
                hint = self._short_preview(self._input_hints[i], 44)
                btn.text = f"点击设置：{title}\n{hint}"


    def _queue_input_editor(self, index):
        """
        设置按钮的轻量入口。

        这里故意不删除 main_panel、不创建编辑器，也不打开 Popup。
        只记录请求并排到下一帧处理，使触摸回调本身和“开始分析”一样轻。
        """
        if not 0 <= index < 3:
            return

        # 防止连续抖动重复排队；下一帧进入设置页后立即解除。
        if getattr(self, "_editor_open_pending", False):
            return
        self._editor_open_pending = True
        self._pending_editor_index = index

        # 同一页先给一个极轻量反馈；不改控件树。
        try:
            self.instructions.text = f"正在打开：{self._input_titles[index]}…"
        except Exception:
            pass

        Clock.schedule_once(self._open_queued_input_editor, 0)

    def _open_queued_input_editor(self, _dt):
        """在触摸事件已经结束后的下一帧，才真正构建/切换设置页。"""
        index = getattr(self, "_pending_editor_index", None)
        self._editor_open_pending = False
        self._pending_editor_index = None

        if index is None or not 0 <= index < 3:
            return

        try:
            self.open_input_editor(index)
        except Exception as e:
            # 如果设置页自身构建失败，直接在主界面显示错误，避免表现成“点了没反应”。
            self.result.text = f"打开设置失败：{e}"

    def open_input_editor(self, index):
        """
        纯按钮输入总入口。

        不再打开 Android EditText / Kivy TextInput 键盘输入框。
        需要文字量较大的项目（两位组合、3-8位组合）提供“从剪贴板导入”。
        """
        if not 0 <= index < 3:
            return

        mode = self.mode.text

        if mode == "口径1取号" and index == 0:
            self._open_rule_button_editor(index, allow_multiple=True)
            return

        if mode == "口径1单项形态取号" and index == 0:
            self._open_single_shape_koujing_editor(index)
            return

        if mode == "形态取号" and index == 0:
            self._open_shape_button_editor(index, "both")
            return

        if mode in {"百个/百十/十个频次统计", "三位组合五条件分析"} and index == 0:
            self._open_mother_number_button_editor(index)
            return

        if mode == "口径1双条件全量交集" and index in (0, 1):
            self._open_rule_button_editor(index, allow_multiple=False)
            return

        if mode == "口径1交集后数字形态轨" and index == 0:
            self._open_track_button_editor(index)
            return

        if mode == "形态筛选":
            if index == 0:
                self._open_shape_button_editor(index, "size")
            elif index == 1:
                self._open_shape_button_editor(index, "parity")
            return

        if mode in {"两位组合命中筛选（按附件）", "两位组合命中筛选（000-999）"}:
            if index == 0:
                self._open_pair_button_editor(index)
            elif index == 1:
                self._open_pair_mode_editor(index)
            return

        if mode == "数字包含 / 去除筛选":
            if index == 0:
                self._open_digit_select_editor(index)
            elif index == 1:
                self._open_digit_filter_mode_editor(index)
            return

        if mode == "三至八位拆两位组合" and index == 0:
            self._open_split_button_editor(index)
            return

        if mode == "百十个定位取号" and index == 0:
            self._open_position_button_editor(index)
            return

        if mode == "组选拆成直选" and index == 0:
            if platform == "android":
                self._open_native_input_editor(index)
            else:
                self._open_kivy_input_editor(index)
            return

        # 理论上不会走到这里；保留兼容提示，不再调用任何键盘输入框。
        self._show_message("输入方式", "这个位置当前没有可用的按钮输入面板。")

    def _popup_shell(self, title):
        """
        兼容旧编辑器代码的接口，但不再创建 Popup。
        所有“设置条件”页面都切换到主界面内的独立编辑页。
        """
        body = BoxLayout(
            orientation="vertical",
            spacing=dp(5),
            padding=[dp(5), dp(5), dp(5), dp(6)],
            size_hint=(1, 1)
        )
        proxy = InlineEditorProxy(self, title, body)
        return proxy, body

    def _add_label(self, body, text, height=48, font_size="14sp"):
        lab = Label(
            text=text,
            size_hint_y=None,
            height=dp(height),
            halign="left",
            valign="middle",
            font_size=font_size
        )
        lab.bind(size=lambda inst, val: setattr(inst, "text_size", (max(dp(10), val[0]-dp(8)), None)))
        body.add_widget(lab)
        return lab

    def _add_button_grid(self, body, specs, cols=3, height=52):
        """specs: [(text, callback), ...]"""
        rows = max(1, (len(specs) + cols - 1) // cols)
        grid = GridLayout(
            cols=cols,
            spacing=dp(5),
            size_hint_y=None,
            height=dp(height) * rows + dp(5) * max(0, rows-1)
        )
        for txt, cb in specs:
            b = Button(text=txt, font_size="15sp")
            b.bind(on_release=cb)
            grid.add_widget(b)
        body.add_widget(grid)
        return grid

    def _open_rule_button_editor(self, index, allow_multiple=False):
        """口径1条件：数字键 + 大小取位 + 奇偶取位，全程无输入框。"""
        target = self._input_widgets[index]
        title = self._input_titles[index]
        popup, body = self._popup_shell(title)

        existing_lines = [x.strip() for x in target.text.splitlines() if x.strip()]
        if not allow_multiple and len(existing_lines) > 1:
            existing_lines = existing_lines[:1]

        state = {
            "mother": "",
            "size_pos": None,
            "parity_pos": None,
            "lines": list(existing_lines),
        }

        # 单条件编辑时，尝试把已有值载入按钮状态。
        if not allow_multiple and existing_lines:
            parsed, err = parse_koujing1(existing_lines[0])
            if not err:
                state["mother"] = parsed["mother"]
                state["size_pos"] = parsed["size_pos"]
                state["parity_pos"] = parsed["parity_pos"]

        preview = self._add_label(body, "", height=72, font_size="16sp")
        self._add_label(body, "① 点数字组成3位母号", height=40)

        digit_specs = []
        for d in "1234567890":
            def make_digit_cb(x):
                def cb(*_):
                    if len(state["mother"]) < 3:
                        state["mother"] += x
                        refresh()
                return cb
            digit_specs.append((d, make_digit_cb(d)))
        self._add_button_grid(body, digit_specs, cols=5, height=50)

        row_specs = [
            ("退一位", lambda *_: (state.__setitem__("mother", state["mother"][:-1]), refresh())),
            ("清空母号", lambda *_: (state.__setitem__("mother", ""), refresh())),
        ]
        self._add_button_grid(body, row_specs, cols=2, height=50)

        self._add_label(body, "② 选择大小取位", height=38)
        size_buttons = {}
        size_grid = GridLayout(cols=3, spacing=dp(5), size_hint_y=None, height=dp(52))
        for pos in ("百十", "百个", "十个"):
            b = Button(text=pos, font_size="15sp")
            size_buttons[pos] = b
            def choose_size(_btn, p=pos):
                state["size_pos"] = None if state["size_pos"] == p else p
                refresh()
            b.bind(on_press=choose_size)
            size_grid.add_widget(b)
        body.add_widget(size_grid)

        self._add_label(body, "③ 选择奇偶取位", height=38)
        parity_buttons = {}
        parity_grid = GridLayout(cols=3, spacing=dp(5), size_hint_y=None, height=dp(52))
        for pos in ("百十", "百个", "十个"):
            b = Button(text=pos, font_size="15sp")
            parity_buttons[pos] = b
            def choose_parity(_btn, p=pos):
                state["parity_pos"] = None if state["parity_pos"] == p else p
                refresh()
            b.bind(on_press=choose_parity)
            parity_grid.add_widget(b)
        body.add_widget(parity_grid)

        def build_current():
            if len(state["mother"]) != 3 or (not state["size_pos"] and not state["parity_pos"]):
                return None
            if state["size_pos"] and state["parity_pos"] and state["size_pos"] == state["parity_pos"]:
                return state["mother"] + state["size_pos"]
            rule = ""
            if state["size_pos"]:
                rule += "大小" + state["size_pos"]
            if state["parity_pos"]:
                rule += "奇偶" + state["parity_pos"]
            return state["mother"] + rule

        def refresh():
            cur = build_current()
            current_text = cur or (
                f"母号：{state['mother'] or '未完成'}；"
                f"大小：{state['size_pos'] or '未选'}；"
                f"奇偶：{state['parity_pos'] or '未选'}"
            )
            if allow_multiple:
                saved = "\n".join(state["lines"]) if state["lines"] else "暂无"
                preview.text = f"当前：{current_text}\n已保存：{saved}"
            else:
                preview.text = f"当前条件：{current_text}"
            for p, b in size_buttons.items():
                b.text = ("✓ " if state["size_pos"] == p else "") + p
            for p, b in parity_buttons.items():
                b.text = ("✓ " if state["parity_pos"] == p else "") + p

        if allow_multiple:
            def add_line(*_):
                cur = build_current()
                if not cur:
                    self._show_message("条件未完成", "请先输入3位母号，并至少选择大小或奇偶其中一项取位。")
                    return
                state["lines"].append(cur)
                state["mother"] = ""
                state["size_pos"] = None
                state["parity_pos"] = None
                refresh()

            def delete_last(*_):
                if state["lines"]:
                    state["lines"].pop()
                refresh()

            self._add_button_grid(body, [
                ("添加本条", add_line),
                ("删除末条", delete_last),
                ("清空全部", lambda *_: (state["lines"].clear(), state.__setitem__("mother", ""), state.__setitem__("size_pos", None), state.__setitem__("parity_pos", None), refresh())),
            ], cols=3, height=52)

            def commit(*_):
                cur = build_current()
                if cur:
                    state["lines"].append(cur)
                if not state["lines"]:
                    self._show_message("没有条件", "请至少添加1条口径1条件。")
                    return
                target.text = "\n".join(state["lines"])
                self._update_input_buttons()
                popup.dismiss()
        else:
            def commit(*_):
                cur = build_current()
                if not cur:
                    self._show_message("条件未完成", "请先输入3位母号，并至少选择大小或奇偶其中一项取位。")
                    return
                target.text = cur
                self._update_input_buttons()
                popup.dismiss()

        self._add_button_grid(body, [
            ("确定", commit),
            ("取消", lambda *_: popup.dismiss()),
        ], cols=2, height=56)

        refresh()
        popup.open()

    def _open_single_shape_koujing_editor(self, index):
        """口径1六种单项形态：三个位置对 × 大小/奇偶，各项独立选择。"""
        target = self._input_widgets[index]
        popup, body = self._popup_shell("口径1单项形态取号")

        options = [
            ("百十大小", "大小", "百十"),
            ("百十奇偶", "奇偶", "百十"),
            ("百个大小", "大小", "百个"),
            ("百个奇偶", "奇偶", "百个"),
            ("十个大小", "大小", "十个"),
            ("十个奇偶", "奇偶", "十个"),
        ]
        option_by_label = {label: (kind, pos) for label, kind, pos in options}

        existing_lines = [x.strip() for x in (target.text or "").splitlines() if x.strip()]
        mother = ""
        selected = set()
        for line in existing_lines:
            parsed, error = parse_koujing1(line)
            if error or not parsed:
                continue
            if not mother:
                mother = parsed["mother"]
            if parsed["mother"] != mother:
                continue
            if parsed["size_pos"]:
                selected.add("".join((parsed["size_pos"], "大小")))
            if parsed["parity_pos"]:
                selected.add("".join((parsed["parity_pos"], "奇偶")))

        # Convert loaded keys to the six visible option labels.
        selected_labels = set()
        for label, kind, pos in options:
            if (pos + kind) in selected:
                selected_labels.add(label)

        state = {"mother": mother, "selected": selected_labels}
        preview = self._add_label(body, "", height=82, font_size="15sp")
        self._add_label(body, "① 输入三位母号", height=36)

        digit_specs = []
        for digit in "1234567890":
            def make_digit_callback(d):
                def click(*_):
                    if len(state["mother"]) < 3:
                        state["mother"] += d
                        refresh()
                return click
            digit_specs.append((digit, make_digit_callback(digit)))
        self._add_button_grid(body, digit_specs, cols=5, height=48)

        self._add_button_grid(body, [
            ("退一位", lambda *_: (state.__setitem__("mother", state["mother"][:-1]), refresh())),
            ("清空母号", lambda *_: (state.__setitem__("mother", ""), refresh())),
        ], cols=2, height=46)

        self._add_label(body, "② 选择独立形态（可多选；每项单独出结果）", height=42)
        option_buttons = {}
        grid = GridLayout(cols=2, spacing=dp(5), size_hint_y=None, height=dp(52) * 3 + dp(10))
        for label, _kind, _pos in options:
            b = Button(text=label, font_size="15sp")
            option_buttons[label] = b

            def toggle(_btn, item=label):
                if item in state["selected"]:
                    state["selected"].remove(item)
                else:
                    state["selected"].add(item)
                refresh()

            b.bind(on_release=toggle)
            grid.add_widget(b)
        body.add_widget(grid)

        def refresh():
            for label, button in option_buttons.items():
                button.text = ("✓ " if label in state["selected"] else "") + label
            chosen = [label for label, _kind, _pos in options if label in state["selected"]]
            preview.text = (
                f"母号：{state['mother'] or '未完成'}\n"
                + "已选：" + ("、".join(chosen) if chosen else "未选择")
            )

        self._add_button_grid(body, [
            ("全选六项", lambda *_: (state["selected"].update(option_by_label), refresh())),
            ("清空选择", lambda *_: (state["selected"].clear(), refresh())),
        ], cols=2, height=46)

        def commit(*_):
            if not re.fullmatch(r"[0-9]{3}", state["mother"]):
                self._show_message("母号未完成", "请先输入完整的三位母号。")
                return
            chosen = [item for item in options if item[0] in state["selected"]]
            if not chosen:
                self._show_message("未选择形态", "请至少选择六项中的一项。")
                return
            lines = []
            for _label, kind, pos in chosen:
                lines.append(f"{state['mother']}{kind}{pos}")
            target.text = "\n".join(lines)
            self._update_input_buttons()
            popup.dismiss()

        self._add_button_grid(body, [
            ("确定", commit),
            ("取消", lambda *_: popup.dismiss()),
        ], cols=2, height=54)
        refresh()
        popup.open()

    def _open_mother_number_button_editor(self, index):
        """输入3位号码；根据当前功能自动分析相应的取位规则。"""
        target = self._input_widgets[index]
        mode = self.mode.text
        is_five_rule = mode == "三位组合五条件分析"
        popup_title = "三位组合" if is_five_rule else "三位母号"
        popup, body = self._popup_shell(popup_title)
        old_value = (target.text or "").strip()
        state = {"mother": old_value if re.fullmatch(r"[0-9]{3}", old_value) else ""}

        preview = self._add_label(body, "", height=82, font_size="16sp")
        self._add_label(body, "点数字组成3位号码（例如525）" if is_five_rule else "点数字组成3位母号（例如999）", height=40)

        digit_specs = []
        for digit in "1234567890":
            def digit_callback(d):
                def click(*_):
                    if len(state["mother"]) < 3:
                        state["mother"] += d
                        refresh()
                return click
            digit_specs.append((digit, digit_callback(digit)))
        self._add_button_grid(body, digit_specs, cols=5, height=50)

        self._add_button_grid(body, [
            ("退一位", lambda *_: (state.__setitem__("mother", state["mother"][:-1]), refresh())),
            ("清空组合" if is_five_rule else "清空母号",
             lambda *_: (state.__setitem__("mother", ""), refresh())),
        ], cols=2, height=50)

        def refresh():
            if is_five_rule:
                detail = "自动分析：百十、百个、十个、大小十个奇偶百十、大小百十奇偶十个"
                label = "当前三位组合"
            else:
                detail = "自动分析位置：百个、百十、十个"
                label = "当前母号"
            preview.text = f"{label}：{state['mother'] or '未输入'}\n{detail}"

        def commit(*_):
            mother = state["mother"]
            if len(mother) != 3:
                prompt = "请输入完整的3位组合。" if is_five_rule else "请输入完整的3位母号。"
                self._show_message("条件未完成", prompt)
                return
            target.text = mother
            self._update_input_buttons()
            popup.dismiss()

        self._add_button_grid(body, [
            ("确定", commit),
            ("取消", lambda *_: popup.dismiss()),
        ], cols=2, height=56)
        refresh()
        popup.open()

    def _open_shape_button_editor(self, index, kind="both"):
        """大小/奇偶形态直接点选，完全不用键盘。"""
        target = self._input_widgets[index]
        popup, body = self._popup_shell(self._input_titles[index])

        allowed = []
        if kind in ("both", "size"):
            allowed += SIZE_SHAPES
        if kind in ("both", "parity"):
            allowed += PARITY_SHAPES

        selected = {x for x in allowed if x in (target.text or "")}
        status = self._add_label(body, "", height=52, font_size="14sp")
        buttons = {}

        def refresh():
            for shape, b in buttons.items():
                b.text = ("✓ " if shape in selected else "") + shape
            s = [x for x in SIZE_SHAPES if x in selected]
            p = [x for x in PARITY_SHAPES if x in selected]
            parts = []
            if kind in ("both", "size"):
                parts.append(f"大小已选 {len(s)} 个")
            if kind in ("both", "parity"):
                parts.append(f"奇偶已选 {len(p)} 个")
            status.text = "；".join(parts) + "\n再次点击可取消。"

        def add_shape_section(label_text, shapes):
            self._add_label(body, label_text, height=38)
            grid = GridLayout(cols=2, spacing=dp(5), size_hint_y=None, height=dp(43)*4 + dp(12))
            for shape in shapes:
                b = Button(text=shape, font_size="15sp")
                buttons[shape] = b
                def toggle(_btn, s=shape):
                    if s in selected:
                        selected.remove(s)
                    else:
                        selected.add(s)
                    refresh()
                b.bind(on_release=toggle)
                grid.add_widget(b)
            body.add_widget(grid)

        if kind in ("both", "size"):
            add_shape_section("大小形态", SIZE_SHAPES)
        if kind in ("both", "parity"):
            add_shape_section("奇偶形态", PARITY_SHAPES)

        def select_all(*_):
            selected.update(allowed)
            refresh()

        def clear_all(*_):
            selected.clear()
            refresh()

        def commit(*_):
            ordered = [x for x in SIZE_SHAPES + PARITY_SHAPES if x in selected]
            target.text = "\n".join(ordered)
            self._update_input_buttons()
            popup.dismiss()

        self._add_button_grid(body, [
            ("全选", select_all),
            ("清空", clear_all),
            ("确定", commit),
            ("取消", lambda *_: popup.dismiss()),
        ], cols=2, height=52)
        refresh()
        popup.open()

    def _open_track_button_editor(self, index):
        """数字形态轨：点选数字 + 4个形态。"""
        target = self._input_widgets[index]
        popup, body = self._popup_shell(self._input_titles[index])

        lines = [x.strip() for x in target.text.splitlines() if x.strip()]
        selected_digits = set(parse_digit_track(lines[0]) if lines else [])
        selected_shapes = [x for x in lines[1:5] if classify_shape_token(x)] if len(lines) > 1 else []

        status = self._add_label(body, "", height=54, font_size="14sp")
        digit_buttons = {}
        shape_buttons = {}

        self._add_label(body, "① 点选数字轨目标（可多选）", height=38)
        dgrid = GridLayout(cols=5, spacing=dp(5), size_hint_y=None, height=dp(105))
        for d in "0123456789":
            b = Button(text=d, font_size="16sp")
            digit_buttons[d] = b
            def toggle_digit(_btn, x=d):
                if x in selected_digits:
                    selected_digits.remove(x)
                else:
                    selected_digits.add(x)
                refresh()
            b.bind(on_release=toggle_digit)
            dgrid.add_widget(b)
        body.add_widget(dgrid)

        self._add_label(body, "② 点选4个形态轨（大小/奇偶可混合）", height=42)
        sgrid = GridLayout(cols=2, spacing=dp(5), size_hint_y=None, height=dp(42)*8 + dp(24))
        for shape in SIZE_SHAPES + PARITY_SHAPES:
            b = Button(text=shape, font_size="15sp")
            shape_buttons[shape] = b
            def toggle_shape(_btn, s=shape):
                if s in selected_shapes:
                    selected_shapes.remove(s)
                else:
                    if len(selected_shapes) >= 4:
                        self._show_message("最多4个形态", "形态轨固定选择4个。请先取消一个再选新的。")
                        return
                    selected_shapes.append(s)
                refresh()
            b.bind(on_release=toggle_shape)
            sgrid.add_widget(b)
        body.add_widget(sgrid)

        def refresh():
            for d, b in digit_buttons.items():
                b.text = ("✓ " if d in selected_digits else "") + d
            for s, b in shape_buttons.items():
                b.text = ("✓ " if s in selected_shapes else "") + s
            status.text = (
                "数字：" + (" ".join(sorted(selected_digits)) if selected_digits else "未选")
                + f"\n形态：{len(selected_shapes)}/4 "
                + ("、".join(selected_shapes) if selected_shapes else "未选")
            )

        def commit(*_):
            if not selected_digits:
                self._show_message("数字未选择", "请至少选择1个数字轨目标。")
                return
            if len(selected_shapes) != 4:
                self._show_message("形态数量不对", "形态轨必须正好选择4个形态。")
                return
            target.text = "数字" + "".join(sorted(selected_digits)) + "\n" + "\n".join(selected_shapes)
            self._update_input_buttons()
            popup.dismiss()

        self._add_button_grid(body, [
            ("清空全部", lambda *_: (selected_digits.clear(), selected_shapes.clear(), refresh())),
            ("确定", commit),
            ("取消", lambda *_: popup.dismiss()),
        ], cols=3, height=52)
        refresh()
        popup.open()

    def _open_pair_button_editor(self, index):
        """两位组合：数字按钮手动添加，或从剪贴板一键导入。"""
        target = self._input_widgets[index]
        popup, body = self._popup_shell(self._input_titles[index])

        pairs = sorted(parse_pair_conditions(target.text))
        buffer = {"text": ""}
        status = self._add_label(body, "", height=92, font_size="14sp")

        def refresh():
            preview = " ".join(pairs[:35])
            if len(pairs) > 35:
                preview += " ……"
            status.text = (
                f"当前两位：{buffer['text'] or '未输入'}\n"
                f"已选 {len(pairs)} 组：{preview or '暂无'}"
            )

        def add_digit(d):
            if len(buffer["text"]) >= 2:
                buffer["text"] = ""
            buffer["text"] += d
            if len(buffer["text"]) == 2:
                p = canonical_pair(buffer["text"])
                if p and p not in pairs:
                    pairs.append(p)
                    pairs.sort()
                buffer["text"] = ""
            refresh()

        specs = []
        for d in "0123456789":
            specs.append((d, lambda _b, x=d: add_digit(x)))
        self._add_button_grid(body, specs, cols=5, height=50)

        def import_clip(*_):
            clip = Clipboard.paste() or ""
            found = sorted(parse_pair_conditions(clip))
            if not found:
                self._show_message("剪贴板没有两位组合", "请先复制类似 01 03 15 68 的两位组合。")
                return
            pairs[:] = found
            buffer["text"] = ""
            refresh()

        def remove_last(*_):
            if pairs:
                pairs.pop()
            refresh()

        def commit(*_):
            if not pairs:
                self._show_message("没有两位组合", "请手动点数字添加，或从剪贴板导入。")
                return
            target.text = " ".join(sorted(set(pairs)))
            self._update_input_buttons()
            popup.dismiss()

        self._add_button_grid(body, [
            ("从剪贴板导入", import_clip),
            ("删除末组", remove_last),
            ("清空全部", lambda *_: (pairs.clear(), buffer.__setitem__("text", ""), refresh())),
            ("确定", commit),
            ("取消", lambda *_: popup.dismiss()),
        ], cols=2, height=52)
        refresh()
        popup.open()

    def _open_pair_mode_editor(self, index):
        target = self._input_widgets[index]
        popup, body = self._popup_shell(self._input_titles[index])
        self._add_label(body, "选择两位命中模式，点击后直接保存。", height=48)

        def choose(value):
            target.text = value
            self._update_input_buttons()
            popup.dismiss()

        self._add_button_grid(body, [
            ("至少1对命中（所有含任一指定两位）", lambda *_: choose("至少1对")),
            ("至少2对命中", lambda *_: choose("至少2对")),
            ("恰好2对命中", lambda *_: choose("恰好2对")),
            ("三对全命中", lambda *_: choose("三对全命中")),
            ("取消", lambda *_: popup.dismiss()),
        ], cols=1, height=56)
        popup.open()

    def _open_digit_select_editor(self, index):
        target = self._input_widgets[index]
        popup, body = self._popup_shell(self._input_titles[index])
        selected = {c for c in target.text if c.isdigit()}
        status = self._add_label(body, "", height=55, font_size="15sp")
        buttons = {}

        grid = GridLayout(cols=5, spacing=dp(5), size_hint_y=None, height=dp(105))
        for d in "0123456789":
            b = Button(text=d, font_size="16sp")
            buttons[d] = b
            def toggle(_btn, x=d):
                if x in selected:
                    selected.remove(x)
                else:
                    selected.add(x)
                refresh()
            b.bind(on_release=toggle)
            grid.add_widget(b)
        body.add_widget(grid)

        def refresh():
            for d, b in buttons.items():
                b.text = ("✓ " if d in selected else "") + d
            status.text = "已选数字：" + (" ".join(sorted(selected)) if selected else "暂无")

        def commit(*_):
            if not selected:
                self._show_message("没有数字", "请至少选择1个数字。")
                return
            target.text = "".join(sorted(selected))
            self._update_input_buttons()
            popup.dismiss()

        self._add_button_grid(body, [
            ("清空", lambda *_: (selected.clear(), refresh())),
            ("确定", commit),
            ("取消", lambda *_: popup.dismiss()),
        ], cols=3, height=52)
        refresh()
        popup.open()

    def _open_digit_filter_mode_editor(self, index):
        target = self._input_widgets[index]
        popup, body = self._popup_shell(self._input_titles[index])
        lines = [x.strip() for x in target.text.splitlines() if x.strip()]
        state = {
            "match": "全部" if lines and "全部" in lines[0] else "任意",
            "action": "去掉" if len(lines) > 1 and "去" in lines[1] else "筛出",
        }
        status = self._add_label(body, "", height=55, font_size="15sp")
        mbuttons, abuttons = {}, {}

        self._add_label(body, "判断方式", height=36)
        g1 = GridLayout(cols=2, spacing=dp(5), size_hint_y=None, height=dp(52))
        for v in ("任意", "全部"):
            b = Button(text=v)
            mbuttons[v] = b
            b.bind(on_release=lambda _b, x=v: (state.__setitem__("match", x), refresh()))
            g1.add_widget(b)
        body.add_widget(g1)

        self._add_label(body, "操作方式", height=36)
        g2 = GridLayout(cols=2, spacing=dp(5), size_hint_y=None, height=dp(52))
        for v in ("筛出", "去掉"):
            b = Button(text=v)
            abuttons[v] = b
            b.bind(on_release=lambda _b, x=v: (state.__setitem__("action", x), refresh()))
            g2.add_widget(b)
        body.add_widget(g2)

        def refresh():
            for v,b in mbuttons.items():
                b.text = ("✓ " if state["match"] == v else "") + v
            for v,b in abuttons.items():
                b.text = ("✓ " if state["action"] == v else "") + v
            status.text = f"当前：{state['match']} + {state['action']}"

        def commit(*_):
            target.text = state["match"] + "\n" + state["action"]
            self._update_input_buttons()
            popup.dismiss()

        self._add_button_grid(body, [
            ("确定", commit),
            ("取消", lambda *_: popup.dismiss()),
        ], cols=2, height=54)
        refresh()
        popup.open()

    def _open_split_button_editor(self, index):
        """3-8位：数字按钮逐组添加，或从剪贴板导入；最终仍只输出合并去重结果。"""
        target = self._input_widgets[index]
        popup, body = self._popup_shell(self._input_titles[index])
        groups = parse_split_inputs(target.text)
        buffer = {"text": ""}
        status = self._add_label(body, "", height=105, font_size="14sp")

        def refresh():
            shown = "、".join(groups[:18])
            if len(groups) > 18:
                shown += "……"
            status.text = (
                f"当前组：{buffer['text'] or '未输入'}（3-8位）\n"
                f"已添加 {len(groups)} 组：{shown or '暂无'}"
            )

        def add_digit(d):
            if len(buffer["text"]) < 8:
                buffer["text"] += d
            refresh()

        specs = [(d, lambda _b, x=d: add_digit(x)) for d in "0123456789"]
        self._add_button_grid(body, specs, cols=5, height=50)

        def add_group(*_):
            s = buffer["text"]
            if not (3 <= len(s) <= 8):
                self._show_message("位数不对", "每组必须是3-8位数字。")
                return
            groups.append(s)
            buffer["text"] = ""
            refresh()

        def import_clip(*_):
            clip = Clipboard.paste() or ""
            found = parse_split_inputs(clip)
            if not found:
                self._show_message("剪贴板没有3-8位数字", "请先复制3-8位数字，例如：345 4567 12345678。")
                return
            groups[:] = found
            buffer["text"] = ""
            refresh()

        def commit(*_):
            if buffer["text"]:
                if 3 <= len(buffer["text"]) <= 8:
                    groups.append(buffer["text"])
                    buffer["text"] = ""
                else:
                    self._show_message("当前组未完成", "当前组必须是3-8位数字，或者先点“退一位/清空当前”。")
                    return
            if not groups:
                self._show_message("没有数据", "请至少添加1组3-8位数字。")
                return
            target.text = "\n".join(groups)
            self._update_input_buttons()
            popup.dismiss()

        self._add_button_grid(body, [
            ("添加本组", add_group),
            ("退一位", lambda *_: (buffer.__setitem__("text", buffer["text"][:-1]), refresh())),
            ("清空当前", lambda *_: (buffer.__setitem__("text", ""), refresh())),
            ("删除末组", lambda *_: (groups.pop() if groups else None, refresh())),
            ("从剪贴板导入", import_clip),
            ("清空全部", lambda *_: (groups.clear(), buffer.__setitem__("text", ""), refresh())),
            ("确定", commit),
            ("取消", lambda *_: popup.dismiss()),
        ], cols=2, height=52)
        refresh()
        popup.open()

    def _open_kivy_input_editor(self, index):
        """桌面/非Android备用输入窗口。"""
        target = self._input_widgets[index]
        title = self._input_titles[index]
        hint = self._input_hints[index]

        outer = BoxLayout(
            orientation="vertical",
            spacing=dp(8),
            padding=dp(8)
        )

        help_label = Label(
            text=(hint or title),
            size_hint_y=None,
            height=dp(58),
            halign="left",
            valign="middle",
            font_size="14sp"
        )
        help_label.bind(
            size=lambda inst, val: setattr(inst, "text_size", (val[0], None))
        )
        outer.add_widget(help_label)

        editor = MobileTextInput(
            text=target.text,
            hint_text=hint,
            multiline=True,
            size_hint_y=1,
            font_size="19sp",
            padding=[dp(14), dp(14), dp(14), dp(14)]
        )
        outer.add_widget(editor)

        row = BoxLayout(size_hint_y=None, height=dp(60), spacing=dp(8))
        paste = Button(text="从剪贴板导入", font_size="15sp")
        ok = Button(text="确定", font_size="17sp")
        clear = Button(text="清空输入", font_size="16sp")
        cancel = Button(text="取消", font_size="16sp")
        row.add_widget(paste)
        row.add_widget(ok)
        row.add_widget(clear)
        row.add_widget(cancel)
        outer.add_widget(row)

        def paste_clipboard(*_):
            clip = Clipboard.paste() or ""
            if not clip.strip():
                self._show_message("剪贴板为空", "请先复制三位组选号码，再点击导入。")
                return
            editor.text = (editor.text.rstrip() + "\n" + clip.strip()).strip() if editor.text.strip() else clip.strip()

        paste.bind(on_release=paste_clipboard)

        pop = Popup(
            title=title,
            content=outer,
            size_hint=(0.97, 0.78),
            auto_dismiss=False
        )

        def commit(*_):
            target.text = editor.text
            editor.focus = False
            self._update_input_buttons()
            pop.dismiss()

        def clear_editor(*_):
            editor.text = ""
            editor.focus = True

        def cancel_edit(*_):
            editor.focus = False
            pop.dismiss()

        ok.bind(on_release=commit)
        clear.bind(on_release=clear_editor)
        cancel.bind(on_release=cancel_edit)
        pop.open()
        Clock.schedule_once(lambda _dt: setattr(editor, "focus", True), 0.18)

    def _apply_native_input_value(self, index, value):
        """在 Kivy 主线程中把 Android 原生输入值写回数据容器。"""
        try:
            self._input_widgets[index].text = value
            self._update_input_buttons()
        finally:
            # 释放 Java 回调引用；此时系统对话框已经关闭。
            self._native_dialog_refs = None

    @run_on_ui_thread
    def _open_native_input_editor(self, index):
        """
        Android 系统原生输入窗口。

        关键点：实际可编辑控件是 android.widget.EditText，
        不再让 Kivy TextInput 处理点击、焦点和三星中文输入法事件。
        """
        from jnius import autoclass

        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        AlertDialogBuilder = autoclass("android.app.AlertDialog$Builder")
        EditText = autoclass("android.widget.EditText")
        InputType = autoclass("android.text.InputType")
        Gravity = autoclass("android.view.Gravity")
        Context = autoclass("android.content.Context")
        InputMethodManager = autoclass("android.view.inputmethod.InputMethodManager")
        WindowManagerLayoutParams = autoclass("android.view.WindowManager$LayoutParams")
        JavaString = autoclass("java.lang.String")

        activity = PythonActivity.mActivity
        target = self._input_widgets[index]
        title = self._input_titles[index]
        hint = self._input_hints[index]

        editor = EditText(activity)
        editor.setText(JavaString(target.text or ""))
        editor.setHint(JavaString(hint or title))
        editor.setSingleLine(False)
        editor.setMinLines(7)
        editor.setMaxLines(14)
        editor.setGravity(Gravity.TOP | Gravity.START)
        editor.setHorizontallyScrolling(False)
        editor.setPadding(32, 24, 32, 24)
        editor.setTextSize(18.0)
        editor.setInputType(
            InputType.TYPE_CLASS_TEXT
            | InputType.TYPE_TEXT_FLAG_MULTI_LINE
            | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
        )
        try:
            editor.setSelectAllOnFocus(False)
        except Exception:
            pass

        def commit_native(_view=None):
            """用原生 View 点击回调提交，避免 DialogInterface 回调在部分设备上漏触发。"""
            try:
                value = str(editor.getText().toString())
                # 显式排到 Kivy 主线程：部分 Android 设备上原生按钮回调与
                # Kivy 的 @mainthread 调度叠加会造成写回未执行、预览不刷新。
                Clock.schedule_once(
                    lambda _dt, i=index, v=value: self._apply_native_input_value(i, v),
                    0
                )
                dialog.dismiss()
            except Exception as exc:
                try:
                    self._show_message("保存输入失败", f"无法保存输入内容：{exc}")
                except Exception:
                    pass

        def cancel_native():
            # 不改原值，只释放引用。
            self._native_dialog_refs = None

        def paste_native():
            """读取系统剪贴板，并直接写回主界面，避免原生输入框二次确认丢失内容。"""
            try:
                clip_text = ""
                try:
                    clipboard = activity.getSystemService(Context.CLIPBOARD_SERVICE)
                    if clipboard is not None and clipboard.hasPrimaryClip():
                        primary = clipboard.getPrimaryClip()
                        if primary is not None and primary.getItemCount() > 0:
                            item = primary.getItemAt(0)
                            # 不同剪贴板来源可能只提供纯文本，也可能需要 coerceToText。
                            try:
                                raw_text = item.getText()
                                if raw_text is not None:
                                    clip_text = str(raw_text.toString())
                            except Exception:
                                pass
                            if not clip_text.strip():
                                coerced = item.coerceToText(activity)
                                if coerced is not None:
                                    clip_text = str(coerced.toString())
                except Exception:
                    clip_text = ""

                # Android 原生接口没有取到文字时，再回退 Kivy 剪贴板。
                if not clip_text.strip():
                    try:
                        clip_text = str(Clipboard.paste() or "")
                    except Exception:
                        clip_text = ""

                clip_text = clip_text.replace("\r\n", "\n").replace("\r", "\n")
                clip_text = clip_text.translate(str.maketrans("０１２３４５６７８９", "0123456789"))
                clip_text = clip_text.strip()
                if not clip_text:
                    self._show_message("剪贴板为空", "没有读取到剪贴板文字。请先复制三位组选号码，再点击导入。")
                    return

                # 直接提交到 Kivy 主界面输入框；导入成功后关闭窗口，随后可直接点“分析”。
                Clock.schedule_once(
                    lambda _dt, i=index, v=clip_text: self._apply_native_input_value(i, v),
                    0
                )
                try:
                    dialog.dismiss()
                except Exception:
                    pass
            except Exception as exc:
                self._show_message("导入失败", f"读取剪贴板失败：{exc}")

        # “确定”也采用 View.OnClickListener：比 AlertDialog 自带的
        # DialogInterface.OnClickListener 在部分 Android/PyJNIus 组合上更可靠。
        negative = _DialogClickListener(cancel_native)
        positive = _ViewClickListener(commit_native)
        neutral = _ViewClickListener(paste_native)

        builder = AlertDialogBuilder(activity)
        builder.setTitle(JavaString(title))
        builder.setView(editor)
        # 先不绑定系统自动关闭回调，show() 后再绑定原生 View 点击监听，
        # 确保读取 EditText 内容、写回 Kivy 数据容器和关闭窗口按顺序执行。
        builder.setPositiveButton(JavaString("确定"), None)
        builder.setNegativeButton(JavaString("取消"), negative)
        # 中性按钮先不绑定自动关闭监听，显示后再设置 View 点击监听，
        # 这样导入剪贴板后输入窗口会保持打开，用户还能继续编辑并点“确定”。
        builder.setNeutralButton(JavaString("从剪贴板导入"), None)

        dialog = builder.create()

        # 保留引用，避免 PyJNIus listener 在对话框关闭前被垃圾回收。
        self._native_dialog_refs = {
            "dialog": dialog,
            "editor": editor,
            "positive": positive,
            "negative": negative,
            "neutral": neutral,
        }

        dialog.show()
        # 确定按钮必须在 show() 后取得 Android 实际 Button 再绑定监听。
        try:
            dialog.getButton(-1).setOnClickListener(positive)
        except Exception as exc:
            self._native_dialog_refs = None
            self._show_message("输入窗口异常", f"无法绑定确定按钮：{exc}")
            try:
                dialog.dismiss()
            except Exception:
                pass
            return
        try:
            dialog.getButton(-3).setOnClickListener(neutral)
        except Exception:
            pass
        self._native_dialog_refs["neutral"] = neutral
        self._native_dialog_refs["positive"] = positive

        try:
            window = dialog.getWindow()
            window.setSoftInputMode(
                WindowManagerLayoutParams.SOFT_INPUT_STATE_ALWAYS_VISIBLE
                | WindowManagerLayoutParams.SOFT_INPUT_ADJUST_RESIZE
            )
        except Exception:
            pass

        # 原生 EditText 直接请求焦点并显式唤起三星/Android系统键盘。
        try:
            editor.requestFocus()
            editor.setSelection(editor.length())
            imm = activity.getSystemService(Context.INPUT_METHOD_SERVICE)
            imm.showSoftInput(editor, InputMethodManager.SHOW_IMPLICIT)
        except Exception:
            pass


    def _open_position_button_editor(self, index):
        """
        百十个定位：三个位置分别点选0-9，可保存多组；全程不用键盘。
        同时支持“从剪贴板导入”多行百十个条件。
        """
        target = self._input_widgets[index]
        popup, body = self._popup_shell(self._input_titles[index])

        existing = [x[0] for x in parse_position_specs(target.text)]
        state = {
            "百": set(),
            "十": set(),
            "个": set(),
            "lines": list(existing),
        }

        status = self._add_label(body, "", height=78, font_size="14sp")
        buttons = {"百": {}, "十": {}, "个": {}}

        def current_line():
            if not state["百"] or not state["十"] or not state["个"]:
                return None
            return (
                "百" + "".join(sorted(state["百"]))
                + "十" + "".join(sorted(state["十"]))
                + "个" + "".join(sorted(state["个"]))
            )

        def refresh():
            for pos in ("百", "十", "个"):
                for d, b in buttons[pos].items():
                    b.text = ("✓ " if d in state[pos] else "") + d

            cur = current_line()
            saved = state["lines"]
            if len(saved) <= 3:
                saved_text = "；".join(saved) if saved else "暂无"
            else:
                saved_text = "；".join(saved[-3:]) + f"；……共{len(saved)}组"

            selected_text = (
                f"百：{''.join(sorted(state['百'])) or '未选'}  "
                f"十：{''.join(sorted(state['十'])) or '未选'}  "
                f"个：{''.join(sorted(state['个'])) or '未选'}"
            )
            status.text = (
                selected_text
                + "\n当前：" + (cur or "三个位置都至少选1个数字")
                + "\n已保存：" + saved_text
            )

        for pos in ("百", "十", "个"):
            self._add_label(body, f"{pos}位：点选数字（可多选）", height=32)
            grid = GridLayout(
                cols=5,
                spacing=dp(4),
                size_hint_y=None,
                height=dp(86)
            )
            for d in "0123456789":
                b = Button(text=d, font_size="15sp")
                buttons[pos][d] = b

                def toggle(_btn, p=pos, x=d):
                    if x in state[p]:
                        state[p].remove(x)
                    else:
                        state[p].add(x)
                    refresh()

                b.bind(on_release=toggle)
                grid.add_widget(b)
            body.add_widget(grid)

        def clear_current():
            state["百"].clear()
            state["十"].clear()
            state["个"].clear()
            refresh()

        def add_current(*_):
            cur = current_line()
            if not cur:
                self._show_message("条件未完成", "百位、十位、个位都至少选择1个数字。")
                return
            state["lines"].append(cur)
            clear_current()

        def delete_last(*_):
            if state["lines"]:
                state["lines"].pop()
            refresh()

        def import_clip(*_):
            clip = Clipboard.paste() or ""
            found = [x[0] for x in parse_position_specs(clip)]
            if not found:
                self._show_message(
                    "剪贴板没有定位条件",
                    "请先复制类似：百379十02468个034 的内容。"
                )
                return
            state["lines"].extend(found)
            refresh()

        self._add_button_grid(body, [
            ("添加本组", add_current),
            ("删除末组", delete_last),
            ("清空当前", lambda *_: clear_current()),
            ("从剪贴板导入", import_clip),
            ("清空全部", lambda *_: (state["lines"].clear(), clear_current())),
        ], cols=3, height=46)

        def commit(*_):
            cur = current_line()
            if cur:
                state["lines"].append(cur)
            if not state["lines"]:
                self._show_message("没有定位条件", "请至少添加1组百十个定位条件。")
                return
            target.text = "\n".join(state["lines"])
            self._update_input_buttons()
            popup.dismiss()

        self._add_button_grid(body, [
            ("确定", commit),
            ("取消", lambda *_: popup.dismiss()),
        ], cols=2, height=50)

        refresh()
        popup.open()

    def on_mode_change(self, _spinner, mode):
        self._unfocus_inputs()
        self._reset_file_roles()
        self.current_exports = {}
        self.current_view_name = None
        self.summary.text = ""
        self.result.text = ""
        self.result_selector.values = ()
        self.result_selector.text = "选择查看结果"

        for widget in self._input_widgets:
            widget.text = ""

        config = {
            "口径1取号": (
                1, False,
                "输入口径1条件，可多行，例如：899百个",
                "", ""
            ),
            "形态取号": (
                1, False,
                "大小或奇偶可单独选择；两类同时选择时取交集。例如：大大大 奇奇奇",
                "", ""
            ),
            "口径1双条件全量交集": (
                2, False,
                "条件A，例如：818十个",
                "条件B，例如：881十个",
                ""
            ),
            "口径1交集后数字形态轨": (
                1, True,
                "第1行数字轨目标；后4行分别设置4个形态轨",
                "", ""
            ),
            "交集 / 不交集": (
                0, True,
                "", "", ""
            ),
            "A分别与多个文件交集": (
                0, True,
                "", "", ""
            ),
            "合并去重": (
                0, True,
                "", "", ""
            ),
            "形态筛选": (
                2, True,
                "输入要去掉的大小形态，可为空",
                "输入要去掉的奇偶形态，可为空",
                ""
            ),
            "二同 / 三同 / 三不同": (
                0, True,
                "", "", ""
            ),
            "两位组合命中筛选（按附件）": (
                2, True,
                "输入两位组合，如：01 03 05 06 ...",
                "输入模式：至少1对（筛出所有包含任一指定两位的组合）/ 至少2对 / 恰好2对 / 三对全命中",
                ""
            ),
            "两位组合命中筛选（000-999）": (
                2, False,
                "输入两位组合，如：01 03 05 06 ...",
                "输入模式：至少1对（筛出所有包含任一指定两位的组合）/ 至少2对 / 恰好2对 / 三对全命中",
                ""
            ),
            "数字包含 / 去除筛选": (
                2, True,
                "输入数字，例如：8 或 368",
                "第1行：任意/全部；第2行：筛出/去掉",
                ""
            ),
            "三至八位拆两位组合": (
                1, False,
                "输入3-8位数字，可多组；最终只输出全部合并去重结果",
                "", ""
            ),
            "半顺以上筛选": (
                0, True,
                "", "", ""
            ),
            "多附件频次统计": (
                0, True,
                "", "", ""
            ),
            "百十个定位取号": (
                1, False,
                "点选百/十/个位数字，可添加多组；也可从剪贴板导入",
                "", ""
            ),
            "百个/百十/十个频次统计": (
                1, False,
                "输入1次3位母号；自动按百十、百个、十个分别生成组合，合并去重，并输出未入选组合",
                "", ""
            ),
            "组选拆成直选": (
                1, True,
                "可直接粘贴多组三位组选号码（空格/换行分隔），也可手动输入或选择TXT附件",
                "", ""
            ),
            "三位组合五条件分析": (
                1, False,
                "输入一个3位组合，例如：525；自动生成5种指定取位规则的组合",
                "", ""
            ),
            "口径1单项形态取号": (
                1, False,
                "输入三位母号，并单独选择百十/百个/十个的大小或奇偶；每项独立出结果",
                "", ""
            ),
        }

        input_count, need_file, h1, h2, h3 = config[mode]
        self._input_hints = [h1, h2, h3]
        self._input_titles = self._mode_input_titles(mode)

        extra = ""
        if mode == "交集 / 不交集":
            extra = " 分别选择A附件、B附件。"
        elif mode == "A分别与多个文件交集":
            extra = " 先选择A，再添加B/C/D附件。"
        elif mode == "合并去重":
            extra = " 添加2个以上附件，不区分角色。"
        elif mode == "多附件频次统计":
            extra = " 添加2个以上附件；同一组合在同一附件内只计1次。"
        elif mode == "口径1交集后数字形态轨":
            extra = " 添加1个或多个TXT附件作为轨道筛选底数；多个附件先合并去重，再按数字轨+4个形态轨筛选。"
        elif mode == "百十个定位取号":
            extra = " 点击下面的设置按钮，直接点选百/十/个位数字，不用键盘。"
        elif mode == "百个/百十/十个频次统计":
            extra = " 输入一个3位母号，程序自动按百十、百个、十个生成三组；输出三组合并去重结果，以及全集中未入选的组合。"
        elif mode == "组选拆成直选":
            extra = " 可手动输入，也可点击输入窗口中的‘从剪贴板导入’粘贴多组三位组选号码（空格、换行均可），还可选择TXT附件；输入与附件合并后去重，再展开所有不同直选排列。"
        elif mode == "三位组合五条件分析":
            extra = " 输入一个三位组合，一次自动分析百十、百个、十个、大小十个奇偶百十、大小百十奇偶十个5种规则；沿用‘口径1取号’规则，集中显示二同、三同、三不同组合。"
        elif mode == "口径1单项形态取号":
            extra = " 输入一个三位母号，六种单项独立选择：百十大小、百十奇偶、百个大小、百个奇偶、十个大小、十个奇偶；可只选一项或多项，每项分别生成全量结果。"
        elif input_count:
            extra = " 点击下面的大输入按钮设置条件。"

        self.instructions.text = "本次只使用当前输入和当前附件。" + extra

        for i, btn in enumerate(self.input_buttons):
            show = i < input_count
            btn.height = dp(60) if show else 0
            btn.opacity = 1 if show else 0
            btn.disabled = not show
            self._input_widgets[i].hint_text = self._input_hints[i]

        self._update_input_buttons()
        self._configure_file_controls(mode, need_file)



    def clear_all(self, *_):
        self._unfocus_inputs()
        for widget in self._input_widgets:
            widget.text = ""
        self._update_input_buttons()
        self._reset_file_roles()

        need_file = self.mode.text in {
            "交集 / 不交集",
            "A分别与多个文件交集",
            "合并去重",
            "多附件频次统计",
            "口径1交集后数字形态轨",
            "形态筛选",
            "二同 / 三同 / 三不同",
            "两位组合命中筛选（按附件）",
            "数字包含 / 去除筛选",
            "半顺以上筛选",
            "组选拆成直选",
        }
        self._configure_file_controls(self.mode.text, need_file)

        self.summary.text = ""
        self.result.text = ""
        self.current_exports = {}
        self.current_view_name = None
        self.result_selector.values = ()
        self.result_selector.text = "选择查看结果"



    def open_files(self, *_):
        """
        兼容入口：
        - 交集/不交集：缺A先选A，缺B再选B
        - A分别与多个文件交集：缺A先选A，否则追加B/C/D
        - 合并去重/多附件频次/口径1交集后数字形态轨：追加附件
        - 其他附件功能：选择单个附件
        """
        mode = self.mode.text
        if mode == "交集 / 不交集":
            target = "A" if self.file_A is None else "B"
        elif mode == "A分别与多个文件交集":
            target = "A" if self.file_A is None else "others"
        elif mode in {"合并去重", "多附件频次统计", "口径1交集后数字形态轨"}:
            target = "append"
        else:
            target = "single"
        self.select_file_role(target)




    def _reset_file_roles(self):
        self.loaded_files = []
        self.file_A = None
        self.file_B = None
        self.file_single = None
        self.file_others = []
        self._append_uri_keys = set()
        self._picker_target = "single"
        self.files_label.text = "未选择附件"

    def _sync_loaded_files(self):
        mode = self.mode.text

        if mode == "交集 / 不交集":
            self.loaded_files = [
                p for p in (self.file_A, self.file_B)
                if p is not None
            ]
            return

        if mode == "A分别与多个文件交集":
            self.loaded_files = (
                ([self.file_A] if self.file_A else [])
                + list(self.file_others)
            )
            return

        if mode in {"合并去重", "多附件频次统计", "口径1交集后数字形态轨"}:
            self.loaded_files = list(self.file_others)
            return

        self.loaded_files = [self.file_single] if self.file_single else []

    def _configure_file_controls(self, mode, need_file):
        self.file_button_row.clear_widgets()

        if not need_file:
            # 关键修复：不能只把父容器 file_row 高度设为0。
            # file_button_row / files_label 自己仍有固定高度，Kivy 不会自动裁剪子控件，
            # 子控件可能伸出0高度父容器，覆盖并拦截上方“点击设置”按钮的触摸。
            # 所以无附件模式必须把父容器和两个子控件一起彻底收起。
            self.file_button_row.height = 0
            self.files_label.height = 0
            self.file_row.height = 0
            self.file_row.opacity = 0
            self.file_row.disabled = True
            self.file_button_row.disabled = True
            self.files_label.disabled = True
            return

        # 需要附件时恢复完整附件区域。
        self.file_button_row.height = dp(56)
        self.files_label.height = dp(54)
        self.file_row.height = dp(116)
        self.file_row.opacity = 1
        self.file_row.disabled = False
        self.file_button_row.disabled = False
        self.files_label.disabled = False

        def make_button(label, callback):
            b = Button(text=label, font_size="15sp")
            b.bind(on_release=callback)
            return b

        if mode == "交集 / 不交集":
            self.file_button_row.add_widget(
                make_button("选择A附件", lambda *_: self.select_file_role("A"))
            )
            self.file_button_row.add_widget(
                make_button("选择B附件", lambda *_: self.select_file_role("B"))
            )

        elif mode == "A分别与多个文件交集":
            self.file_button_row.add_widget(
                make_button("选择A附件", lambda *_: self.select_file_role("A"))
            )
            self.file_button_row.add_widget(
                make_button("添加B/C/D附件", lambda *_: self.select_file_role("others"))
            )

        elif mode in {"合并去重", "多附件频次统计", "口径1交集后数字形态轨"}:
            self.file_button_row.add_widget(
                make_button("添加附件", lambda *_: self.select_file_role("append"))
            )

        else:
            self.file_button_row.add_widget(
                make_button("选择TXT附件", lambda *_: self.select_file_role("single"))
            )

        self._refresh_loaded_files_label()

    def select_file_role(self, target):
        self._unfocus_inputs()
        self._picker_target = target

        if platform == "android":
            try:
                self._open_android_file_picker()
            except Exception as e:
                self._show_message(
                    "附件选择失败",
                    f"无法打开系统文件选择器：\n{e}"
                )
            return

        self._open_desktop_file_picker(target)

    def _open_desktop_file_picker(self, target):
        def sort_by_modified_desc(files, _file_system):
            # Kivy 传入的 files 已是完整路径；第二个参数是文件系统对象。
            def modified_time(full_path):
                try:
                    return os.path.getmtime(full_path)
                except OSError:
                    return 0
            return sorted(files, key=modified_time, reverse=True)

        chooser = FileChooserListView(
            path=os.path.expanduser("~"),
            filters=["*.txt"],
            multiselect=target in {"others", "append"},
            sort_func=sort_by_modified_desc
        )

        box = BoxLayout(orientation="vertical")
        box.add_widget(chooser)

        row = BoxLayout(size_hint_y=None, height=dp(48))
        ok = Button(text="确定")
        cancel = Button(text="取消")
        row.add_widget(ok)
        row.add_widget(cancel)
        box.add_widget(row)

        pop = Popup(
            title="选择TXT附件",
            content=box,
            size_hint=(0.95, 0.9)
        )

        def choose(*_args):
            chosen = chooser.selection[:]
            if chosen:
                self._assign_selected_paths(target, chosen)
            pop.dismiss()

        ok.bind(on_release=choose)
        cancel.bind(on_release=lambda *_a: pop.dismiss())
        pop.open()

    def _assign_selected_paths(self, target, paths):
        valid = [p for p in paths if p]
        if not valid:
            return

        if target == "A":
            self.file_A = valid[0]

        elif target == "B":
            self.file_B = valid[0]

        elif target == "single":
            self.file_single = valid[0]

        elif target in {"others", "append"}:
            for p in valid:
                if p not in self.file_others:
                    self.file_others.append(p)

        self._sync_loaded_files()
        self._refresh_loaded_files_label()


    def _attachment_policy(self):
        mode = self.mode.text

        if mode == "交集 / 不交集":
            return "exact", 2

        if mode == "口径1交集后数字形态轨":
            return "minimum", 1

        if mode in {"A分别与多个文件交集", "合并去重", "多附件频次统计"}:
            return "minimum", 2

        if mode in {
            "形态筛选",
            "二同 / 三同 / 三不同",
            "两位组合命中筛选（按附件）",
            "数字包含 / 去除筛选",
            "半顺以上筛选",
        }:
            return "single", 1

        return "single", 1

    def _apply_selected_paths(self, paths):
        """非Android/已是本地路径时，也遵循相同的附件累计规则。"""
        valid = [p for p in paths if p]
        if not valid:
            return

        policy, limit = self._attachment_policy()

        if policy == "single":
            self.loaded_files = [valid[0]]
            return

        if policy == "exact":
            remain = max(0, limit - len(self.loaded_files))
            if remain:
                self.loaded_files.extend(valid[:remain])
            return

        # minimum：持续追加，并按路径去重
        for p in valid:
            if p not in self.loaded_files:
                self.loaded_files.append(p)

    def _attachment_status_text(self):
        n = len(self.loaded_files)
        mode = self.mode.text
        policy, limit = self._attachment_policy()

        if policy == "single":
            return f"当前已选择 {n} 个附件。" if n else "尚未选择附件。"

        if policy == "exact":
            if n >= limit:
                return f"附件已齐：{n}/{limit}。可以开始分析。"
            return f"当前 {n}/{limit}，还需要选择 {limit - n} 个附件。"

        # minimum
        if n >= limit:
            return f"当前已选择 {n} 个附件，可以开始分析；还可以继续追加。"
        return f"当前已选择 {n} 个附件，至少还需要 {limit - n} 个。"


    def _android_tree_uri_file(self):
        return os.path.join(App.get_running_app().user_data_dir, "attachment_tree_uri.txt")

    def _get_saved_android_tree_uri(self):
        """读取已授权目录；权限由 Android 的 persistable URI permission 保留。"""
        if self._android_tree_uri is not None:
            return self._android_tree_uri
        path = self._android_tree_uri_file()
        if not os.path.exists(path):
            return None
        try:
            from jnius import autoclass
            Uri = autoclass("android.net.Uri")
            raw = open(path, "r", encoding="utf-8").read().strip()
            if raw:
                self._android_tree_uri = Uri.parse(raw)
        except Exception:
            self._android_tree_uri = None
        return self._android_tree_uri

    def _launch_android_tree_picker(self):
        """首次选择或更换附件目录；Android新版本请选Download内实际存放TXT的子文件夹。"""
        from jnius import autoclass
        from android import activity as android_activity

        Intent = autoclass("android.content.Intent")
        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        Uri = autoclass("android.net.Uri")
        DocumentsContract = autoclass("android.provider.DocumentsContract")

        if not getattr(self, "_android_picker_bound", False):
            android_activity.bind(on_activity_result=self._on_android_activity_result)
            self._android_picker_bound = True

        intent = Intent(Intent.ACTION_OPEN_DOCUMENT_TREE)
        flags = (Intent.FLAG_GRANT_READ_URI_PERMISSION
                 | Intent.FLAG_GRANT_WRITE_URI_PERMISSION
                 | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION
                 | Intent.FLAG_GRANT_PREFIX_URI_PERMISSION)
        intent.addFlags(flags)
        # Android 8+ 尽量从 Download 打开；不同文件管理器可能忽略此提示。
        try:
            if autoclass("android.os.Build$VERSION").SDK_INT >= 26:
                initial = Uri.parse(
                    "content://com.android.externalstorage.documents/document/primary%3ADownload"
                )
                intent.putExtra(DocumentsContract.EXTRA_INITIAL_URI, initial)
        except Exception:
            pass
        PythonActivity.mActivity.startActivityForResult(intent, 9048)

    def _open_android_file_picker(self):
        """应用内附件列表：每次查询都按修改时间从新到旧排序。"""
        tree_uri = self._get_saved_android_tree_uri()
        if tree_uri is None:
            self._launch_android_tree_picker()
            return
        self._show_android_tree_file_list(tree_uri)

    def _query_android_tree_txt_files(self, tree_uri):
        from jnius import autoclass
        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        DocumentsContract = autoclass("android.provider.DocumentsContract")
        resolver = PythonActivity.mActivity.getContentResolver()
        root_id = DocumentsContract.getTreeDocumentId(tree_uri)
        children_uri = DocumentsContract.buildChildDocumentsUriUsingTree(tree_uri, root_id)
        cursor = resolver.query(children_uri, None, None, None, None)
        if cursor is None:
            raise RuntimeError("无法读取所选文件夹。请重新授权存放TXT附件的文件夹。")

        records = []
        try:
            name_idx = cursor.getColumnIndex("_display_name")
            id_idx = cursor.getColumnIndex("document_id")
            mime_idx = cursor.getColumnIndex("mime_type")
            modified_idx = cursor.getColumnIndex("last_modified")
            while cursor.moveToNext():
                name = str(cursor.getString(name_idx)) if name_idx >= 0 else ""
                if not name.lower().endswith(".txt"):
                    continue
                doc_id = str(cursor.getString(id_idx)) if id_idx >= 0 else ""
                if not doc_id:
                    continue
                modified = int(cursor.getLong(modified_idx)) if modified_idx >= 0 else 0
                mime = str(cursor.getString(mime_idx)) if mime_idx >= 0 and not cursor.isNull(mime_idx) else ""
                doc_uri = DocumentsContract.buildDocumentUriUsingTree(tree_uri, doc_id)
                records.append({"name": name, "modified": modified, "mime": mime, "uri": doc_uri})
        finally:
            cursor.close()
        records.sort(key=lambda x: x["modified"], reverse=True)
        return records

    def _show_android_tree_file_list(self, tree_uri):
        from datetime import datetime
        try:
            records = self._query_android_tree_txt_files(tree_uri)
        except Exception as exc:
            self._android_tree_uri = None
            try:
                os.remove(self._android_tree_uri_file())
            except Exception:
                pass
            self._show_message("附件目录不可用", f"授权可能已失效：{exc}\n请重新选择存放TXT附件的文件夹。Android新版本不能直接授权整个Download根目录，请选择其中的子文件夹。")
            self._launch_android_tree_picker()
            return

        if not records:
            box = BoxLayout(orientation="vertical", spacing=dp(8), padding=dp(10))
            box.add_widget(Label(
                text="当前文件夹没有找到TXT文件。\n请重新选择实际存放附件的文件夹（Android新版本需选择Download内的子文件夹）。",
                halign="left", valign="middle"
            ))
            change = Button(text="重新选择文件夹", size_hint_y=None, height=dp(48))
            close = Button(text="取消", size_hint_y=None, height=dp(48))
            box.add_widget(change)
            box.add_widget(close)
            empty_pop = Popup(title="没有TXT附件", content=box, size_hint=(0.9, 0.35), auto_dismiss=False)
            change.bind(on_release=lambda *_: (empty_pop.dismiss(), self._launch_android_tree_picker()))
            close.bind(on_release=lambda *_: empty_pop.dismiss())
            empty_pop.open()
            return

        multi = self._picker_target in {"others", "append"}
        outer = BoxLayout(orientation="vertical", spacing=dp(5), padding=dp(6))
        info = Label(
            text="附件按修改日期从新到旧排列（最新在最上面）\n" + ("可多选附件" if multi else "请选择1个附件"),
            size_hint_y=None, height=dp(48), font_size="13sp", halign="left", valign="middle"
        )
        info.bind(size=lambda inst, val: setattr(inst, "text_size", (val[0], None)))
        outer.add_widget(info)

        scroll = ScrollView(do_scroll_x=False)
        listing = GridLayout(cols=1, spacing=dp(2), size_hint_y=None)
        listing.bind(minimum_height=listing.setter("height"))
        checks = []
        for idx, record in enumerate(records):
            row = BoxLayout(size_hint_y=None, height=dp(54), spacing=dp(6))
            check = CheckBox(size_hint_x=None, width=dp(44))
            checks.append(check)
            def checkbox_changed(widget, active, this_idx=idx):
                if active and not multi:
                    for other_idx, other in enumerate(checks):
                        if other_idx != this_idx and other.active:
                            other.active = False
            check.bind(active=checkbox_changed)
            row.add_widget(check)

            try:
                date_text = datetime.fromtimestamp(record["modified"] / 1000).strftime("%Y-%m-%d %H:%M") if record["modified"] else "修改时间未知"
            except Exception:
                date_text = "修改时间未知"
            detail = Label(
                text=f"{record['name']}\n{date_text}",
                halign="left", valign="middle", font_size="13sp"
            )
            detail.bind(size=lambda inst, val: setattr(inst, "text_size", (val[0], val[1])))
            row.add_widget(detail)
            listing.add_widget(row)
        scroll.add_widget(listing)
        outer.add_widget(scroll)

        buttons = BoxLayout(size_hint_y=None, height=dp(50), spacing=dp(6))
        choose_btn = Button(text="确定")
        change_btn = Button(text="更换目录")
        cancel_btn = Button(text="取消")
        buttons.add_widget(choose_btn)
        buttons.add_widget(change_btn)
        buttons.add_widget(cancel_btn)
        outer.add_widget(buttons)
        pop = Popup(title="选择TXT附件（修改日期排序）", content=outer, size_hint=(0.97, 0.92), auto_dismiss=False)

        def choose_files(*_):
            selected = [records[i]["uri"] for i, c in enumerate(checks) if c.active]
            if not selected:
                self._show_message("尚未选择", "请先勾选要添加的TXT附件。")
                return
            pop.dismiss()
            self._import_android_tree_uris(selected, self._picker_target)

        def change_folder(*_):
            pop.dismiss()
            self._launch_android_tree_picker()

        choose_btn.bind(on_release=choose_files)
        change_btn.bind(on_release=change_folder)
        cancel_btn.bind(on_release=lambda *_: pop.dismiss())
        pop.open()

    def _import_android_tree_uris(self, uris, target):
        """复用原有附件角色/多选规则，把选中的SAF文件复制到App私有目录。"""
        imported, errors, skipped = [], [], 0
        if target in {"A", "B", "single"}:
            for i, uri in enumerate(uris, start=1):
                try:
                    path = self._copy_android_uri_to_local(uri, i)
                    imported = [path]
                    break
                except Exception as exc:
                    errors.append(f"第{i}个附件：{exc}")
            if imported:
                path = imported[0]
                if target == "A":
                    self.file_A = path
                    role_name = "A"
                elif target == "B":
                    self.file_B = path
                    role_name = "B"
                else:
                    self.file_single = path
                    role_name = "当前"
                self._sync_loaded_files()
                self._refresh_loaded_files_label()
                nums = self.read_file(path)
                self._show_message("附件已读取", f"{role_name}附件：{os.path.basename(path)}\n识别到 {len(nums)} 注。")
            else:
                self._show_message("附件读取失败", "没有任何附件能够读取。\n" + "\n".join(errors))
            return

        for i, uri in enumerate(uris, start=1):
            uri_key = str(uri)
            if uri_key in self._append_uri_keys:
                skipped += 1
                continue
            try:
                path = self._copy_android_uri_to_local(uri, len(self.file_others) + len(imported) + 1)
                imported.append((uri_key, path))
            except Exception as exc:
                errors.append(f"第{i}个附件：{exc}")
        for uri_key, path in imported:
            self.file_others.append(path)
            self._append_uri_keys.add(uri_key)
        self._sync_loaded_files()
        self._refresh_loaded_files_label()
        details = [f"{os.path.basename(path)}：{len(self.read_file(path))}注" for _key, path in imported]
        if target == "others":
            roles = [f"{chr(65 + idx)}={os.path.basename(path)}" for idx, path in enumerate(self.file_others, start=1)]
            msg = "当前角色：\n" + (f"A={os.path.basename(self.file_A)}\n" if self.file_A else "A=未选择\n") + ("\n".join(roles) if roles else "B/C/D尚未选择")
        else:
            msg = f"当前已添加 {len(self.file_others)} 个附件。"
        if details:
            msg += "\n\n本次新增：\n" + "\n".join(details)
        if skipped:
            msg += f"\n\n已忽略重复附件 {skipped} 个。"
        if errors:
            msg += "\n\n未能读取：\n" + "\n".join(errors)
        self._show_message("附件已读取", msg)

    @mainthread

    @mainthread
    def _on_android_activity_result(self, request_code, result_code, data):
        if request_code == 9048:
            try:
                from jnius import autoclass
                Activity = autoclass("android.app.Activity")
                Intent = autoclass("android.content.Intent")
                PythonActivity = autoclass("org.kivy.android.PythonActivity")
                if result_code != Activity.RESULT_OK or data is None:
                    self._show_message(
                        "尚未授权附件目录",
                        "请在系统文件选择器中打开 Download/下载 文件夹，再选择实际存放TXT附件的子文件夹并确认。\n"
                        "Android 11及以上版本可能不允许直接授权整个Download根目录。"
                    )
                    return
                tree_uri = data.getData()
                if tree_uri is None:
                    self._show_message("目录授权失败", "没有读取到文件夹地址，请重新选择 Download/下载 文件夹。")
                    return
                flags = int(data.getFlags())
                take_flags = flags & (Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
                if not (take_flags & Intent.FLAG_GRANT_READ_URI_PERMISSION):
                    take_flags |= Intent.FLAG_GRANT_READ_URI_PERMISSION
                PythonActivity.mActivity.getContentResolver().takePersistableUriPermission(tree_uri, take_flags)
                self._android_tree_uri = tree_uri
                with open(self._android_tree_uri_file(), "w", encoding="utf-8") as f:
                    f.write(str(tree_uri))
                self._show_android_tree_file_list(tree_uri)
            except Exception as exc:
                self._show_message("目录授权失败", f"无法保存文件夹访问权限：{exc}")
            return

        if request_code != 9047:
            return

        try:
            from jnius import autoclass

            Activity = autoclass("android.app.Activity")
            if result_code != Activity.RESULT_OK or data is None:
                return

            uris = []
            clip = data.getClipData()

            if clip is not None:
                for i in range(clip.getItemCount()):
                    uri = clip.getItemAt(i).getUri()
                    if uri is not None:
                        uris.append(uri)
            else:
                uri = data.getData()
                if uri is not None:
                    uris.append(uri)

            if not uris:
                self._show_message(
                    "附件选择",
                    "没有读取到任何TXT附件。"
                )
                return

            target = self._picker_target
            imported = []
            errors = []
            skipped = 0

            # A/B/单附件：只使用第一个能正常读取的TXT
            if target in {"A", "B", "single"}:
                for i, uri in enumerate(uris, start=1):
                    try:
                        path = self._copy_android_uri_to_local(uri, i)
                        imported = [path]
                        break
                    except Exception as e:
                        errors.append(f"第{i}个附件：{e}")

                if imported:
                    path = imported[0]
                    if target == "A":
                        self.file_A = path
                        role_name = "A"
                    elif target == "B":
                        self.file_B = path
                        role_name = "B"
                    else:
                        self.file_single = path
                        role_name = "当前"

                    self._sync_loaded_files()
                    self._refresh_loaded_files_label()

                    nums = self.read_file(path)
                    self._show_message(
                        "附件已读取",
                        f"{role_name}附件：{os.path.basename(path)}\n"
                        f"识别到 {len(nums)} 注。"
                    )
                else:
                    self._show_message(
                        "附件读取失败",
                        "没有任何附件能够读取。\n"
                        + "\n".join(errors)
                    )
                return

            # B/C/D 或合并去重：允许一次或多次追加。
            for i, uri in enumerate(uris, start=1):
                uri_key = str(uri)

                if uri_key in self._append_uri_keys:
                    skipped += 1
                    continue

                try:
                    path = self._copy_android_uri_to_local(
                        uri,
                        len(self.file_others) + len(imported) + 1
                    )
                    imported.append((uri_key, path))
                except Exception as e:
                    errors.append(f"第{i}个附件：{e}")

            for uri_key, path in imported:
                self.file_others.append(path)
                self._append_uri_keys.add(uri_key)

            self._sync_loaded_files()
            self._refresh_loaded_files_label()

            details = []
            for _uri_key, path in imported:
                details.append(
                    f"{os.path.basename(path)}："
                    f"{len(self.read_file(path))}注"
                )

            msg = ""
            if target == "others":
                roles = []
                for idx, path in enumerate(self.file_others, start=1):
                    role = chr(65 + idx)   # 1->B, 2->C, 3->D
                    roles.append(f"{role}={os.path.basename(path)}")
                msg = "当前角色：\n"
                msg += (
                    f"A={os.path.basename(self.file_A)}\n"
                    if self.file_A else
                    "A=未选择\n"
                )
                msg += "\n".join(roles) if roles else "B/C/D尚未选择"
            else:
                msg = f"当前已添加 {len(self.file_others)} 个附件。"

            if details:
                msg += "\n\n本次新增：\n" + "\n".join(details)
            if skipped:
                msg += f"\n\n已忽略重复附件 {skipped} 个。"
            if errors:
                msg += "\n\n未能读取：\n" + "\n".join(errors)

            self._show_message("附件已读取", msg)

        except Exception as e:
            self._show_message("附件读取失败", str(e))

    def _android_uri_display_name(self, resolver, uri, fallback):
        try:
            OpenableColumns = __import__("jnius").autoclass("android.provider.OpenableColumns")
            cursor = resolver.query(uri, None, None, None, None)
            if cursor is not None:
                try:
                    idx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                    if idx >= 0 and cursor.moveToFirst():
                        name = cursor.getString(idx)
                        if name:
                            return str(name)
                finally:
                    cursor.close()
        except Exception:
            pass
        return fallback

    def _copy_android_uri_to_local(self, uri, index):
        """
        把 content:// URI 内容复制到 App 自己的 imports 目录。
        TXT通常只有几KB，逐字节读取足够稳定，且不依赖外部存储权限。
        """
        from jnius import autoclass

        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        resolver = PythonActivity.mActivity.getContentResolver()

        name = self._android_uri_display_name(
            resolver,
            uri,
            f"附件_{index}.txt"
        )
        name = re.sub(r'[\\/:*?"<>|]', "_", name)
        if not name.lower().endswith(".txt"):
            name += ".txt"

        import_dir = os.path.join(
            App.get_running_app().user_data_dir,
            "imports"
        )
        os.makedirs(import_dir, exist_ok=True)

        # 避免多个同名附件互相覆盖。
        base, ext = os.path.splitext(name)
        out_path = os.path.join(import_dir, name)
        suffix = 1
        while os.path.exists(out_path):
            out_path = os.path.join(import_dir, f"{base}_{suffix}{ext}")
            suffix += 1

        stream = resolver.openInputStream(uri)
        if stream is None:
            raise RuntimeError("无法打开附件")

        try:
            with open(out_path, "wb") as f:
                while True:
                    b = stream.read()
                    if b == -1:
                        break
                    f.write(bytes((b & 0xFF,)))
        finally:
            try:
                stream.close()
            except Exception:
                pass

        # 立刻验证是否能解析到三位组合，避免“选到了但后续得到0注”。
        nums = self.read_file(out_path)
        if not nums:
            try:
                os.remove(out_path)
            except Exception:
                pass
            raise RuntimeError("TXT中没有识别到三位组合")

        return out_path



    def _refresh_loaded_files_label(self):
        mode = self.mode.text

        if mode == "交集 / 不交集":
            a = os.path.basename(self.file_A) if self.file_A else "未选择"
            b = os.path.basename(self.file_B) if self.file_B else "未选择"
            self.files_label.text = f"A={a}\nB={b}"
            return

        if mode == "A分别与多个文件交集":
            lines = [
                "A=" + (
                    os.path.basename(self.file_A)
                    if self.file_A else
                    "未选择"
                )
            ]

            for i, path in enumerate(self.file_others, start=1):
                role = chr(65 + i)  # B/C/D...
                lines.append(f"{role}={os.path.basename(path)}")

            if len(lines) > 4:
                shown = lines[:4]
                shown.append(f"……共 {len(lines)} 个角色附件")
                lines = shown

            self.files_label.text = "；".join(lines)
            return

        if mode in {"合并去重", "多附件频次统计", "口径1交集后数字形态轨"}:
            if not self.file_others:
                self.files_label.text = "未选择附件"
            else:
                names = [os.path.basename(p) for p in self.file_others]
                shown = "、".join(names[:2])
                if len(names) > 2:
                    shown += "……"
                self.files_label.text = (
                    f"已选 {len(names)} 个附件：{shown}"
                )
            return

        if self.file_single:
            self.files_label.text = (
                "已选：" + os.path.basename(self.file_single)
            )
        else:
            self.files_label.text = "未选择附件"

    def read_file(self, path):
        data = open(path, "rb").read()
        for enc in ["utf-8-sig", "utf-8", "gb18030", "gbk"]:
            try:
                return parse_numbers(data.decode(enc))
            except Exception:
                pass
        return []

    def _summary_only(self, text):
        """从旧结果文本中只保留统计、形态、闭环等信息，不把组合正文塞进摘要框。"""
        lines = (text or "").splitlines()
        kept = []
        skip_numeric = False
        for line in lines:
            s = line.strip()
            if not s:
                if kept and kept[-1] != "":
                    kept.append("")
                continue
            # section_text/pair_section_text 的标题行保留，后面的纯数字行丢弃
            if s.startswith("【") and ("注" in s or "组" in s):
                kept.append(s)
                skip_numeric = True
                continue
            if re.fullmatch(r"(?:\d{3})(?:\s+\d{3})*", s):
                continue
            if re.fullmatch(r"(?:\d{2})(?:\s+\d{2})*", s):
                continue
            if s == "（无）":
                continue
            kept.append(line)
        while kept and kept[-1] == "":
            kept.pop()
        return "\n".join(kept)

    def _normalize_export_values(self, values):
        if isinstance(values, str):
            # 兼容拆两位功能旧格式；优先抓两/三位纯数字。
            vals = re.findall(r"(?<!\d)(?:\d{2}|\d{3})(?!\d)", values)
            return vals if vals else [values]
        return list(values)

    def _show_message(self, title, message):
        box = BoxLayout(orientation="vertical", spacing=dp(8), padding=dp(8))
        lab = Label(text=message, halign="left", valign="top")
        lab.bind(size=lambda inst, val: setattr(inst, "text_size", (val[0], None)))
        box.add_widget(lab)
        close = Button(text="确定", size_hint_y=None, height=dp(48))
        box.add_widget(close)
        pop = Popup(title=title, content=box, size_hint=(0.92, 0.55))
        close.bind(on_release=lambda *_: pop.dismiss())
        pop.open()


    def _scroll_result_top(self, *_):
        try:
            self.result.cursor = (0, 0)
            self.result.scroll_x = 0
            self.result.scroll_y = 0
        except Exception:
            pass


    def set_exports(self, **named):
        # do_* 在调用本方法前，self.result.text 中已经写好了统计、闭环和组合。
        raw = self.result.text
        self.current_exports = named
        names = list(named.keys())

        summary = self._summary_only(raw)
        if names:
            result_list = "\n".join(f"{i+1}. {name}" for i, name in enumerate(names))
            summary = (summary + "\n\n可查看/保存的结果：\n" + result_list).strip()
        self.summary.text = summary

        self.result_selector.values = names

        if names:
            self.current_view_name = names[0]
            self.result_selector.text = names[0]
            self.show_result(names[0])
        else:
            self.current_view_name = None
            self.result_selector.text = "选择查看结果"


    def on_result_selected(self, _spinner, name):
        if name in self.current_exports:
            self.current_view_name = name
            self.show_result(name)


    def show_result(self, name):
        values = self.current_exports.get(name)
        if values is None:
            return

        # 三位组合四规则功能保存的是一份完整报告，不应把报告标题/注数当成号码重新计数。
        if self.mode.text == "三位组合五条件分析" and name == "三位组合五条件分析_完整报告":
            self.result.text = values
            Clock.schedule_once(self._scroll_result_top, 0)
            return

        if isinstance(values, str):
            body = values
            vals = re.findall(r"(?<!\d)(?:\d{2}|\d{3})(?!\d)", values)
            count = len(vals)
            unit = "组" if vals and all(len(x) == 2 for x in vals) else "注"
        else:
            vals = sorted(set(values))
            body = "\n".join(
                " ".join(vals[i:i + 10])
                for i in range(0, len(vals), 10)
            ) if vals else "（无）"
            count = len(vals)
            unit = "组" if vals and all(len(x) == 2 for x in vals) else "注"

        self.result.text = f"【{name}】 共 {count} {unit}\n\n{body}"
        Clock.schedule_once(self._scroll_result_top, 0)

    def open_full_result(self, *_):
        name = self.current_view_name
        if not name or name not in self.current_exports:
            self._show_message("提示", "请先选择一个结果。")
            return
        values = self.current_exports[name]
        if isinstance(values, str):
            body = values
        else:
            vals = sorted(set(values))
            body = "\n".join(" ".join(vals[i:i+10]) for i in range(0, len(vals), 10))
        box = BoxLayout(orientation="vertical", spacing=dp(6), padding=dp(6))
        txt = TextInput(text=body, readonly=True, multiline=True)
        box.add_widget(txt)
        close = Button(text="关闭", size_hint_y=None, height=dp(48))
        box.add_widget(close)
        pop = Popup(title=name, content=box, size_hint=(0.97, 0.95))
        close.bind(on_release=lambda *_: pop.dismiss())
        pop.open()
        def top(*_):
            try:
                txt.cursor=(0,0); txt.scroll_x=0; txt.scroll_y=0
            except Exception:
                pass
        Clock.schedule_once(top, 0.1)

    def export_results(self, *_):
        if not self.current_exports:
            self.result.text += "\n\n没有可导出的结果。"
            return
        export_dir = os.path.join(App.get_running_app().user_data_dir, "exports")
        os.makedirs(export_dir, exist_ok=True)
        written = []
        for name, values in self.current_exports.items():
            safe = re.sub(r"[\\/:*?\"<>|]", "_", name)
            path = os.path.join(export_dir, safe + ".txt")
            text = values if isinstance(values, str) else format_txt(values)
            with open(path, "w", encoding="utf-8-sig") as f:
                f.write(text)
            written.append(path)
        self._show_message("导出完成", "已导出到App目录：\n" + "\n".join(written))

    def _export_items(self):
        """Return [(filename, text), ...] for the current results."""
        items = []
        for name, values in self.current_exports.items():
            safe = re.sub(r'[\\/:*?"<>|]', "_", name)
            filename = safe + ".txt"
            content = values if isinstance(values, str) else format_txt(values)
            items.append((filename, content))
        return items

    def _save_android_download(self, filename, content):
        """稳定保存TXT到公共 Download/数字分析工具 目录。"""
        from jnius import autoclass

        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        BuildVersion = autoclass("android.os.Build$VERSION")
        Environment = autoclass("android.os.Environment")
        activity = PythonActivity.mActivity

        # 先在App私有目录生成一个临时TXT，确保Python写文件本身稳定。
        cache_dir = os.path.join(App.get_running_app().user_data_dir, "export_cache")
        os.makedirs(cache_dir, exist_ok=True)
        private_file = os.path.join(cache_dir, filename)
        with open(private_file, "w", encoding="utf-8-sig") as f:
            f.write(content)

        if BuildVersion.SDK_INT >= 29:
            # Android 10+：使用官方 MediaStore。
            # 注意：PyJNIus访问Java嵌套类必须用 $，不能用 MediaStore.MediaColumns。
            MediaStoreDownloads = autoclass("android.provider.MediaStore$Downloads")
            ContentValues = autoclass("android.content.ContentValues")
            FileInputStream = autoclass("java.io.FileInputStream")
            FileUtils = autoclass("android.os.FileUtils")

            resolver = activity.getContentResolver()

            # 直接使用 Android ContentResolver 的标准列名，避免不同ROM下嵌套类常量反射失败。
            values = ContentValues()
            values.put("_display_name", filename)
            values.put("mime_type", "text/plain")
            values.put(
                "relative_path",
                Environment.DIRECTORY_DOWNLOADS + "/数字分析工具"
            )

            uri = resolver.insert(MediaStoreDownloads.EXTERNAL_CONTENT_URI, values)
            if uri is None:
                raise RuntimeError("无法在手机下载目录创建TXT文件")

            out_stream = resolver.openOutputStream(uri)
            if out_stream is None:
                raise RuntimeError("无法打开手机下载文件")

            in_stream = FileInputStream(private_file)
            try:
                FileUtils.copy(in_stream, out_stream)
                out_stream.flush()
            finally:
                try:
                    in_stream.close()
                except Exception:
                    pass
                try:
                    out_stream.close()
                except Exception:
                    pass

            return "Download/数字分析工具/" + filename

        # Android 9及以下：直接写公共Download目录。
        base = Environment.getExternalStoragePublicDirectory(
            Environment.DIRECTORY_DOWNLOADS
        ).getAbsolutePath()
        folder = os.path.join(base, "数字分析工具")
        os.makedirs(folder, exist_ok=True)
        public_file = os.path.join(folder, filename)

        with open(private_file, "rb") as src_f, open(public_file, "wb") as dst_f:
            dst_f.write(src_f.read())

        return public_file

    def _clipboard_copy(self, text):
        if not text:
            self._show_message("复制失败", "当前没有可复制的内容。")
            return
        try:
            Clipboard.copy(text)
            self._show_message("复制成功", "结果已经复制到系统剪贴板。")
        except Exception as e:
            self._show_message("复制失败", str(e))

    def copy_current_result(self, *_):
        name = self.current_view_name
        if not name or name not in self.current_exports:
            self._show_message("复制失败", "请先选择一个结果。")
            return

        values = self.current_exports[name]
        if isinstance(values, str):
            body = values
        else:
            body = format_txt(values)

        # 复制当前结果时只复制实际数据，不附带结果标题。
        # 标题中可能包含“10组”等数字，目标窗口按两位数字解析时，
        # 会把标题里的“10”误识别成一组号码并规范化为“01”。
        self._clipboard_copy(body)

    def copy_all_results(self, *_):
        if not self.current_exports:
            self._show_message("复制失败", "当前没有可复制的结果。")
            return

        blocks = []
        for name, values in self.current_exports.items():
            if isinstance(values, str):
                body = values
            else:
                body = format_txt(values)
            blocks.append(f"【{name}】\n{body}")

        self._clipboard_copy("\n\n".join(blocks))

    def export_current_to_download(self, *_):
        name = self.current_view_name
        if not name or name not in self.current_exports:
            self._show_message("提示", "请先选择要保存的结果。")
            return
        if platform != "android":
            self._show_message("提示", "保存到下载仅在Android APK中使用。")
            return
        values = self.current_exports[name]
        safe = re.sub(r'[\\/:*?"<>|]', "_", name)
        filename = safe + ".txt"
        content = values if isinstance(values, str) else format_txt(values)
        try:
            path = self._save_android_download(filename, content)
            self._show_message("保存成功", "已保存：\n" + path)
        except Exception as e:
            self._show_message("保存失败", str(e))

    def export_results_to_download(self, *_):
        if not self.current_exports:
            self._show_message("提示", "没有可保存的结果。")
            return
        if platform != "android":
            self._show_message("提示", "保存到下载仅在Android APK中使用。")
            return
        written, failed = [], []
        for filename, content in self._export_items():
            try:
                written.append(self._save_android_download(filename, content))
            except Exception as e:
                failed.append(f"{filename}：{e}")
        msg = ""
        if written:
            msg += "已保存到 Download/数字分析工具：\n" + "\n".join(written)
        if failed:
            msg += "\n\n保存失败：\n" + "\n".join(failed)
        self._show_message("保存结果", msg or "没有生成文件。")


    def run_analysis(self, *_):
        self._unfocus_inputs()
        mode = self.mode.text
        self.current_exports = {}
        self.current_view_name = None
        self.summary.text = ""
        self.result.text = ""
        self.result_selector.values = ()
        self.result_selector.text = "选择查看结果"

        try:
            fn = getattr(self, "do_" + str(MODES.index(mode) + 1))
            fn()

            # 正常分析函数会调用 set_exports；错误信息则直接显示。
            if not self.current_exports and self.result.text:
                self.summary.text = self.result.text
                Clock.schedule_once(self._scroll_result_top, 0)

        except Exception as e:
            self.summary.text = "运行失败"
            self.result.text = f"运行出错：{e}"
            Clock.schedule_once(self._scroll_result_top, 0)

    def do_1(self):
        lines = [x.strip() for x in self.input1.text.splitlines() if x.strip()]
        if not lines:
            self.result.text = "请输入口径1条件。"
            return
        out, exports = [], {}
        for line in lines:
            p, err = parse_koujing1(line)
            if err:
                out.append(f"{line}：{err}")
                continue

            r = run_koujing1_normal(p["mother"], p["size_pos"], p["parity_pos"])

            # 口径1未入选：000-999 中除去“全量正常出号”的全部组合。
            # ALL_NUMBERS 本身已按 000 -> 999 升序，因此结果天然保持升序。
            full_set = set(r["full"])
            not_selected = [n for n in ALL_NUMBERS if n not in full_set]

            out += [
                f"【{line}】",
                f"母号大小：{r['mother_size']}",
                f"母号奇偶：{r['mother_parity']}",
                f"大小正常入选{len(r['allowed_size'])}形态：" + "、".join(r["allowed_size"]),
                f"奇偶正常入选{len(r['allowed_parity'])}形态：" + "、".join(r["allowed_parity"]),
                f"全量正常出号：{len(r['full'])} 注",
                f"未入选组合：{len(not_selected)} 注",
                f"二同+三同：{len(r['same23'])} 注",
                f"三不同：{len(r['different'])} 注",
                f"入选闭环：{len(r['same23'])} + {len(r['different'])} = {len(r['full'])} √",
                f"总量闭环：{len(r['full'])} + {len(not_selected)} = 1000 √",
                section_text("全量", r["full"]),
                section_text("未入选组合", not_selected),
                section_text("二同+三同", r["same23"]),
                section_text("三不同", r["different"]),
                ""
            ]

            base = normalize_rule_text(line)
            exports[f"{base}_全量_{len(r['full'])}注"] = r["full"]
            exports[f"{base}_未入选_{len(not_selected)}注"] = not_selected
            exports[f"{base}_二同三同_{len(r['same23'])}注"] = r["same23"]
            exports[f"{base}_三不同_{len(r['different'])}注"] = r["different"]

        self.result.text = "\n".join(out)
        self.set_exports(**exports)

    def do_2(self):
        """形态取号：大小、奇偶可分别单独筛选；两类同时选择时取交集。"""
        text_all = self.input1.text or ""
        size_selected = [x for x in SIZE_SHAPES if x in text_all]
        parity_selected = [x for x in PARITY_SHAPES if x in text_all]

        if not size_selected and not parity_selected:
            self.result.text = (
                "请至少输入1个有效形态：\n"
                "大小形态：大大大、大大小、大小大、大小小、小大大、小大小、小小大、小小小\n"
                "奇偶形态：奇奇奇、奇奇偶、奇偶奇、奇偶偶、偶奇奇、偶奇偶、偶偶奇、偶偶偶"
            )
            return

        # 大小与奇偶先分别生成各自号码集合；两类都选择时，只保留同时满足两类的号码（交集）。
        size_full = [n for n in ALL_NUMBERS if size_selected and size_shape(n) in size_selected]
        parity_full = [n for n in ALL_NUMBERS if parity_selected and parity_shape(n) in parity_selected]
        if size_selected and parity_selected:
            full_set = set(size_full) & set(parity_full)
            filter_desc = "大小形态与奇偶形态取交集（必须同时满足）"
        elif size_selected:
            full_set = set(size_full)
            filter_desc = "仅按大小形态筛选"
        else:
            full_set = set(parity_full)
            filter_desc = "仅按奇偶形态筛选"
        full = [n for n in ALL_NUMBERS if n in full_set]

        same23 = [n for n in full if repeat_type(n) != "三不同"]
        diff = [n for n in full if repeat_type(n) == "三不同"]

        self.result.text = "\n".join([
            "输入方式：大小和奇偶形态共用一个输入框；两类同时选择时取交集",
            f"筛选规则：{filter_desc}",
            f"大小入选形态（{len(size_selected)}个）：" + ("、".join(size_selected) if size_selected else "未选择"),
            f"大小筛选号码：{len(size_full)} 注" if size_selected else "大小筛选号码：未选择",
            f"奇偶入选形态（{len(parity_selected)}个）：" + ("、".join(parity_selected) if parity_selected else "未选择"),
            f"奇偶筛选号码：{len(parity_full)} 注" if parity_selected else "奇偶筛选号码：未选择",
            f"全量入选：{len(full)} 注",
            f"二同+三同：{len(same23)} 注",
            f"三不同：{len(diff)} 注",
            f"闭环：{len(same23)} + {len(diff)} = {len(full)} √",
            section_text("全量", full),
            section_text("二同+三同", same23),
            section_text("三不同", diff),
        ])
        self.set_exports(**{
            f"形态取号_全量_{len(full)}注": full,
            f"形态取号_二同三同_{len(same23)}注": same23,
            f"形态取号_三不同_{len(diff)}注": diff,
        })

    def do_3(self):
        pa, ea = parse_koujing1(self.input1.text.strip())
        pb, eb = parse_koujing1(self.input2.text.strip())
        if ea or eb:
            self.result.text = f"A：{ea or '正常'}\nB：{eb or '正常'}"
            return
        A = set(run_koujing1(pa["mother"], pa["size_pos"], pa["parity_pos"])["full"])
        B = set(run_koujing1(pb["mother"], pb["size_pos"], pb["parity_pos"])["full"])
        inter = sorted(A & B)
        ao = sorted(A - B)
        bo = sorted(B - A)
        non = sorted((A - B) | (B - A))
        union = sorted(A | B)
        self.result.text = "\n".join([
            f"A全量：{len(A)} 注",
            f"B全量：{len(B)} 注",
            f"交集：{len(inter)} 注",
            f"A独有：{len(ao)} 注",
            f"B独有：{len(bo)} 注",
            f"不交集合并：{len(non)} 注",
            f"合并去重：{len(union)} 注",
            f"闭环：{len(A)} + {len(B)} = 2×{len(inter)} + {len(non)} = {len(A)+len(B)} √",
            section_text("A全量", sorted(A)),
            section_text("B全量", sorted(B)),
            section_text("交集", inter),
            section_text("A独有", ao),
            section_text("B独有", bo),
            section_text("不交集合并", non),
            section_text("合并去重", union),
        ])
        self.set_exports(**{
            f"A全量_{len(A)}注": sorted(A),
            f"B全量_{len(B)}注": sorted(B),
            f"交集_{len(inter)}注": inter,
            f"A独有_{len(ao)}注": ao,
            f"B独有_{len(bo)}注": bo,
            f"不交集合并_{len(non)}注": non,
            f"合并去重_{len(union)}注": union,
        })

    def do_4(self):
        """对添加的TXT附件合并去重后，执行数字轨与4个形态轨筛选。"""
        if not self.need_files(minimum=1):
            return

        lines = [x.strip() for x in self.input1.text.splitlines() if x.strip()]
        if len(lines) < 5:
            self.result.text = "输入需要5行：第1行数字轨，后4行分别为4个形态轨。"
            return

        digits = parse_digit_track(lines[0])
        shapes = lines[1:5]
        if not digits:
            self.result.text = "数字轨无法识别，请至少选择1个数字。"
            return
        if len(shapes) != 4 or len(set(shapes)) != 4 or any(classify_shape_token(x) is None for x in shapes):
            self.result.text = "4个形态轨必须是4个不同的有效完整形态（大小/奇偶可混合）。"
            return

        # 一个或多个TXT附件都作为原始底数；多个附件先合并去重。
        file_rows = []
        file_sets = []
        empty_files = []
        for path in self.loaded_files:
            nums = set(self.read_file(path))
            if not nums:
                empty_files.append(os.path.basename(path))
                continue
            file_sets.append(nums)
            file_rows.append((os.path.basename(path), len(nums)))

        if empty_files:
            self.result.text = "以下附件没有识别到有效三位组合，请检查TXT内容：\n" + "\n".join(empty_files)
            return
        if not file_sets:
            self.result.text = "附件中没有识别到有效三位组合。"
            return

        base = sorted(set().union(*file_sets))
        db, bc = run_digit_track(base, digits)
        valid_shapes, sb, cd = run_shape_track(base, shapes)
        final_in = sorted(set(bc) & set(cd))
        final_out = sorted(set(base) - set(final_in))

        out = [
            f"附件数量：{len(file_rows)} 个",
        ]
        for idx, (name, count) in enumerate(file_rows, start=1):
            out.append(f"附件{idx}：{name} = {count} 注")
        out += [
            f"附件合并去重底数：{len(base)} 注",
            "数字轨目标：" + "、".join(digits),
        ]
        for count in sorted(db):
            out.append(section_text(f"数字轨出现{count}次", db[count]))
        out += [
            section_text("数字BC（出现2次+3次）", bc),
            "形态轨：" + "、".join(x for x, _ in valid_shapes),
        ]
        for count in sorted(sb):
            out.append(section_text(f"形态轨出现{count}次", sb[count]))
        out += [
            section_text("形态CD（出现3次+4次）", cd),
            section_text("最终入选 BC∩CD", final_in),
            section_text("最终不入选", final_out),
            f"最终闭环：{len(final_in)} + {len(final_out)} = {len(base)} √",
        ]
        self.result.text = "\n".join(out)

        exports = {
            f"附件合并去重底数_{len(base)}注": base,
            f"数字BC_{len(bc)}注": bc,
            f"形态CD_{len(cd)}注": cd,
            f"最终入选_{len(final_in)}注": final_in,
            f"最终不入选_{len(final_out)}注": final_out,
        }
        for count, vals in db.items():
            exports[f"数字轨_出现{count}次_{len(vals)}注"] = vals
        for count, vals in sb.items():
            exports[f"形态轨_出现{count}次_{len(vals)}注"] = vals
        self.set_exports(**exports)


    def need_files(self, count=None, minimum=None):
        mode = self.mode.text

        if mode == "交集 / 不交集":
            if not self.file_A or not self.file_B:
                self.result.text = (
                    "请先分别选择A附件和B附件。"
                )
                return False

        elif mode == "A分别与多个文件交集":
            if not self.file_A or not self.file_others:
                self.result.text = (
                    "请先选择A附件，并至少添加1个B/C/D附件。"
                )
                return False

        elif mode == "口径1交集后数字形态轨":
            if len(self.file_others) < 1:
                self.result.text = "请先添加至少1个TXT附件，作为数字形态轨的筛选底数。"
                return False

        elif mode in {"合并去重", "多附件频次统计"}:
            if len(self.file_others) < 2:
                self.result.text = (
                    f"至少需要2个TXT附件，目前 {len(self.file_others)} 个。"
                )
                return False

        else:
            if count == 1 and not self.file_single:
                self.result.text = "请先选择1个TXT附件。"
                return False

        self._sync_loaded_files()
        n = len(self.loaded_files)

        if count is not None and n != count:
            self.result.text = (
                f"需要选择 {count} 个TXT附件，目前 {n} 个。"
            )
            return False

        if minimum is not None and n < minimum:
            self.result.text = (
                f"至少需要选择 {minimum} 个TXT附件，目前 {n} 个。"
            )
            return False

        return True

    def do_5(self):
        if not self.need_files(count=2):
            return
        A = set(self.read_file(self.loaded_files[0]))
        B = set(self.read_file(self.loaded_files[1]))
        inter = sorted(A & B)
        ao = sorted(A - B)
        bo = sorted(B - A)
        non = sorted((A - B) | (B - A))
        union = sorted(A | B)
        self.result.text = "\n".join([
            f"A：{len(A)} 注", f"B：{len(B)} 注", f"交集：{len(inter)} 注",
            f"A独有：{len(ao)} 注", f"B独有：{len(bo)} 注",
            f"不交集合并：{len(non)} 注", f"合并去重：{len(union)} 注",
            f"闭环：{len(A)} + {len(B)} = 2×{len(inter)} + {len(non)} = {len(A)+len(B)} √",
            section_text("交集", inter), section_text("A独有", ao), section_text("B独有", bo),
            section_text("不交集合并", non), section_text("合并去重", union),
        ])
        self.set_exports(**{
            f"交集_{len(inter)}注": inter,
            f"A独有_{len(ao)}注": ao,
            f"B独有_{len(bo)}注": bo,
            f"不交集合并_{len(non)}注": non,
            f"合并去重_{len(union)}注": union,
        })

    def do_6(self):
        if not self.need_files(minimum=2):
            return
        A = set(self.read_file(self.loaded_files[0]))
        out = [f"A：{len(A)} 注"]
        exports = {}
        for i, path in enumerate(self.loaded_files[1:], start=1):
            label = chr(65 + i)
            B = set(self.read_file(path))
            inter = sorted(A & B)
            ao = sorted(A - B)
            bo = sorted(B - A)
            non = sorted((A - B) | (B - A))
            out += [
                f"\n【A 与 {label}】{os.path.basename(path)}",
                f"{label}：{len(B)} 注",
                f"A∩{label}：{len(inter)} 注",
                f"A独有：{len(ao)} 注",
                f"{label}独有：{len(bo)} 注",
                f"不交集合并：{len(non)} 注",
                f"闭环：{len(A)} + {len(B)} = 2×{len(inter)} + {len(non)} = {len(A)+len(B)} √",
                section_text(f"A∩{label}", inter),
                section_text(f"A独有（相对{label}）", ao),
                section_text(f"{label}独有", bo),
                section_text(f"A与{label}不交集合并", non),
            ]
            exports[f"A与{label}交集_{len(inter)}注"] = inter
            exports[f"A对{label}独有_{len(ao)}注"] = ao
            exports[f"{label}独有_{len(bo)}注"] = bo
            exports[f"A与{label}不交集合并_{len(non)}注"] = non
        self.result.text = "\n".join(out)
        self.set_exports(**exports)

    def do_7(self):
        if not self.need_files(minimum=2):
            return
        sets, details, total = [], [], 0
        for p in self.loaded_files:
            vals = set(self.read_file(p))
            sets.append(vals)
            total += len(vals)
            details.append(f"{os.path.basename(p)}：{len(vals)} 注")
        merged = sorted(set().union(*sets))
        dup = total - len(merged)
        self.result.text = "\n".join(details + [
            f"累计：{total} 注",
            f"合并去重：{len(merged)} 注",
            f"重复计数：{dup}",
            f"闭环：{total} - {dup} = {len(merged)} √",
            section_text("合并去重", merged),
        ])
        self.set_exports(**{f"合并去重_{len(merged)}注": merged})

    def do_8(self):
        if not self.need_files(count=1):
            return
        size_remove = [x for x in SIZE_SHAPES if x in self.input1.text]
        parity_remove = [x for x in PARITY_SHAPES if x in self.input2.text]
        original = self.read_file(self.loaded_files[0])
        remain, removed = [], []
        for n in original:
            bad = size_shape(n) in size_remove or parity_shape(n) in parity_remove
            (removed if bad else remain).append(n)
        self.result.text = "\n".join([
            f"原始：{len(original)} 注",
            f"剩余：{len(remain)} 注",
            f"去掉：{len(removed)} 注",
            f"闭环：{len(remain)} + {len(removed)} = {len(original)} √",
            section_text("剩余组合", remain),
            section_text("被去掉组合", removed),
        ])
        self.set_exports(**{
            f"剩余_{len(remain)}注": remain,
            f"被去掉_{len(removed)}注": removed,
        })

    def do_9(self):
        if not self.need_files(count=1):
            return
        original = self.read_file(self.loaded_files[0])
        two, three, diff = [], [], []
        for n in original:
            t = repeat_type(n)
            (two if t == "二同" else three if t == "三同" else diff).append(n)
        same = sorted(two + three)
        self.result.text = "\n".join([
            f"原始：{len(original)} 注",
            f"二同：{len(two)} 注",
            f"三同：{len(three)} 注",
            f"二同+三同：{len(same)} 注",
            f"三不同：{len(diff)} 注",
            f"闭环：{len(same)} + {len(diff)} = {len(original)} √",
            section_text("二同+三同", same),
            section_text("三不同", diff),
            section_text("二同", two),
            section_text("三同", three),
        ])
        self.set_exports(**{
            f"二同三同_{len(same)}注": same,
            f"三不同_{len(diff)}注": diff,
            f"二同_{len(two)}注": two,
            f"三同_{len(three)}注": three,
        })

    def parse_pair_mode(self):
        t = self.input2.text.strip()
        if "至少1" in t or "所有含" in t:
            return "至少1对命中"
        if "恰好" in t:
            return "恰好两对命中"
        if "三" in t and "全" in t:
            return "三对全命中"
        return "两对命中（至少2对）"

    def pair_common(self, base, prefix=""):
        pairs = parse_pair_conditions(self.input1.text)
        if not pairs:
            self.result.text = "请输入有效两位组合。"
            return
        pmode = self.parse_pair_mode()
        selected, rejected = run_pair_filter(base, pairs, pmode)
        same = [n for n in selected if repeat_type(n) != "三不同"]
        diff = [n for n in selected if repeat_type(n) == "三不同"]
        self.result.text = "\n".join([
            f"两位条件：{len(pairs)}组",
            f"模式：{pmode}",
            f"原始：{len(base)} 注",
            f"符合：{len(selected)} 注",
            f"不符合：{len(rejected)} 注",
            f"符合中的二同+三同：{len(same)} 注",
            f"符合中的三不同：{len(diff)} 注",
            f"总闭环：{len(selected)} + {len(rejected)} = {len(base)} √",
            f"分类闭环：{len(same)} + {len(diff)} = {len(selected)} √",
            section_text("符合条件全量", selected),
            section_text("不符合条件", rejected),
            section_text("二同+三同", same),
            section_text("三不同", diff),
        ])
        self.set_exports(**{
            f"{prefix}两位命中_符合_{len(selected)}注": selected,
            f"{prefix}两位命中_不符合_{len(rejected)}注": rejected,
            f"{prefix}两位命中_二同三同_{len(same)}注": same,
            f"{prefix}两位命中_三不同_{len(diff)}注": diff,
        })

    def do_10(self):
        if not self.need_files(count=1):
            return
        self.pair_common(self.read_file(self.loaded_files[0]))

    def do_11(self):
        self.pair_common(ALL_NUMBERS, prefix="000-999_")

    def do_12(self):
        if not self.need_files(count=1):
            return
        digits = []
        for c in self.input1.text:
            if c.isdigit() and c not in digits:
                digits.append(c)
        if not digits:
            self.result.text = "请输入数字。"
            return
        lines = [x.strip() for x in self.input2.text.splitlines() if x.strip()]
        match_all = bool(lines and "全部" in lines[0])
        remove_action = bool(len(lines) > 1 and "去" in lines[1])
        original = self.read_file(self.loaded_files[0])
        matched, unmatched = [], []
        for n in original:
            ok = all(d in n for d in digits) if match_all else any(d in n for d in digits)
            (matched if ok else unmatched).append(n)
        if remove_action:
            result, other, rn, on = unmatched, matched, "去掉后剩余", "被去掉"
        else:
            result, other, rn, on = matched, unmatched, "符合条件", "不符合条件"
        self.result.text = "\n".join([
            "数字：" + "、".join(digits),
            "判断方式：" + ("必须同时含全部" if match_all else "含任意一个"),
            "操作：" + ("去掉符合条件的组合" if remove_action else "筛出符合条件的组合"),
            f"原始：{len(original)} 注",
            f"{rn}：{len(result)} 注",
            f"{on}：{len(other)} 注",
            f"闭环：{len(result)} + {len(other)} = {len(original)} √",
            section_text(rn, result),
            section_text(on, other),
        ])
        self.set_exports(**{
            f"{rn}_{len(result)}注": result,
            f"{on}_{len(other)}注": other,
        })

    def do_13(self):
        tokens = parse_split_inputs(self.input1.text)
        if not tokens:
            self.result.text = "请输入3-8位数字。"
            return

        merged = set()
        for t in tokens:
            merged.update(split_to_pairs(t))

        merged = sorted(merged)
        self.result.text = pair_section_text("合并去重结果", merged)
        self.set_exports(**{
            f"三至八位拆两位_合并去重_{len(merged)}组": merged
        })

    def do_14(self):
        if not self.need_files(count=1):
            return
        original = self.read_file(self.loaded_files[0])
        half = [n for n in original if sequence_type(n) == "半顺"]
        full = [n for n in original if sequence_type(n) == "全顺"]
        non = [n for n in original if sequence_type(n) == "非半顺"]
        hm = sorted(half + full)
        self.result.text = "\n".join([
            f"原始：{len(original)} 注",
            f"半顺：{len(half)} 注",
            f"全顺：{len(full)} 注",
            f"半顺以上：{len(hm)} 注",
            f"非半顺以上：{len(non)} 注",
            f"分类闭环1：{len(half)} + {len(full)} = {len(hm)} √",
            f"分类闭环2：{len(hm)} + {len(non)} = {len(original)} √",
            section_text("半顺以上", hm),
            section_text("半顺", half),
            section_text("全顺", full),
            section_text("非半顺以上", non),
        ])
        self.set_exports(**{
            f"半顺以上_{len(hm)}注": hm,
            f"半顺_{len(half)}注": half,
            f"全顺_{len(full)}注": full,
            f"非半顺以上_{len(non)}注": non,
        })


    def do_15(self):
        """多附件频次统计：按“出现于几个附件”计频次，每个附件内部先去重。"""
        if not self.need_files(minimum=2):
            return

        self._sync_loaded_files()
        datasets = []
        file_rows = []
        for path in self.loaded_files:
            nums = set(self.read_file(path))
            datasets.append(nums)
            file_rows.append((os.path.basename(path), len(nums)))

        frequency = {}
        for nums in datasets:
            for n in nums:
                frequency[n] = frequency.get(n, 0) + 1

        n_files = len(datasets)
        buckets = {
            k: sorted(n for n, c in frequency.items() if c == k)
            for k in range(1, n_files + 1)
        }
        union = sorted(frequency)
        one_two = sorted(set(buckets.get(1, [])) | set(buckets.get(2, [])))

        # 两个闭环：
        # 1) 各频次桶的“不同组合数”合计 = 总并集数
        # 2) 频次×桶注数的加权和 = 各附件内部去重后的注数总和
        bucket_total = sum(len(v) for v in buckets.values())
        weighted_total = sum(k * len(v) for k, v in buckets.items())
        file_total = sum(len(nums) for nums in datasets)

        out = [
            f"附件数量：{n_files} 个",
            "频次口径：同一组合出现在1个附件=1次；同一附件内部重复只计1次。",
        ]
        for idx, (name, count) in enumerate(file_rows, start=1):
            out.append(f"附件{idx}：{name} = {count} 注")
        out.append("")

        for k in range(1, n_files + 1):
            out.append(f"出现{k}次：{len(buckets[k])} 注")
        out += [
            f"出现1/2次合并：{len(one_two)} 注",
            f"全部并集：{len(union)} 注",
            f"闭环1：各频次桶合计 {bucket_total} = 并集 {len(union)} √",
            f"闭环2：Σ(频次×注数) {weighted_total} = 各附件注数合计 {file_total} √",
        ]

        for k in range(1, n_files + 1):
            out.append(section_text(f"出现{k}次", buckets[k]))
        out.append(section_text("出现1/2次合并", one_two))
        out.append(section_text("全部并集", union))

        self.result.text = "\n".join(out)

        exports = {}
        for k in range(1, n_files + 1):
            exports[f"频次_出现{k}次_{len(buckets[k])}注"] = buckets[k]
        exports[f"频次_出现1或2次合并_{len(one_two)}注"] = one_two
        exports[f"频次_全部并集_{len(union)}注"] = union
        self.set_exports(**exports)

    def do_16(self):
        """百十个定位取号：支持多组，逐组生成并给出总合并去重与闭环。"""
        specs = parse_position_specs(self.input1.text)
        if not specs:
            self.result.text = "请至少设置1组百十个定位条件。"
            return

        out = [f"定位组数：{len(specs)} 组"]
        exports = {}
        all_occurrences = []
        combo_group_count = {}

        for idx, (canonical, hundreds, tens, ones) in enumerate(specs, start=1):
            nums = position_spec_numbers(hundreds, tens, ones)
            expected = len(hundreds) * len(tens) * len(ones)

            out += [
                f"第{idx}组：{canonical}",
                f"计算：{len(hundreds)}×{len(tens)}×{len(ones)} = {expected} 注",
                f"本组实际：{len(nums)} 注，闭环 √" if len(nums) == expected else f"本组实际：{len(nums)} 注，闭环需复核",
                section_text(f"第{idx}组 {canonical}", nums),
            ]

            exports[f"定位第{idx}组_{canonical}_{len(nums)}注"] = nums
            all_occurrences.extend(nums)
            for n in nums:
                combo_group_count[n] = combo_group_count.get(n, 0) + 1

        merged = sorted(set(all_occurrences))
        repeated = sorted(n for n, c in combo_group_count.items() if c >= 2)
        raw_total = len(all_occurrences)
        duplicate_occurrences = raw_total - len(merged)

        out += [
            f"各组注数合计（未去重）：{raw_total} 注",
            f"全部合并去重：{len(merged)} 注",
            f"重复出现量：{duplicate_occurrences} 注",
            f"跨组重复组合：{len(repeated)} 注",
            f"总闭环：{len(merged)} + {duplicate_occurrences} = {raw_total} √",
            section_text("全部合并去重", merged),
            section_text("跨组重复组合", repeated),
        ]

        exports[f"百十个定位_全部合并去重_{len(merged)}注"] = merged
        exports[f"百十个定位_跨组重复组合_{len(repeated)}注"] = repeated

        self.result.text = "\n".join(out)
        self.set_exports(**exports)


    def do_17(self):
        """按母号分别生成百个/百十/十个三组口径1正常结果，再统计出现1/2/3次。"""
        mother = (self.input1.text or "").strip()
        if not re.fullmatch(r"[0-9]{3}", mother):
            self.result.text = "请输入3位母号，例如：999。"
            return

        result = run_three_position_frequency(mother)
        positions = ("百个", "百十", "十个")
        buckets = result["buckets"]
        out = [
            f"母号：{mother}",
            "分析范围：000-999（共1000注）",
            "生成规则：分别按口径1正常取号，依次分析百个、百十、十个；三组结果作为三份数据统计频次。",
        ]
        for position in positions:
            out.append(f"{mother}{position}：{len(result['position_sets'][position])}注")

        union = sorted(set().union(*(set(result["position_sets"][p]) for p in positions)))
        not_selected = buckets[0]
        if len(union) != result["union_count"]:
            raise ValueError("三组合并去重数量与频次统计不一致。")
        if set(union) & set(not_selected) or len(union) + len(not_selected) != 1000:
            raise ValueError("合并去重结果与未入选组合未能互补覆盖000-999全集。")

        out.append("")
        for k in (1, 2, 3):
            out.append(f"出现{k}次：{len(buckets[k])}注")
        out.extend([
            f"三组合并去重：{len(union)}注",
            f"未入选组合（出现0次）：{len(not_selected)}注",
            f"合并与未入选闭环：{len(union)} + {len(not_selected)} = 1000 √",
            f"频次桶闭环：{len(buckets[0])} + {len(buckets[1])} + {len(buckets[2])} + {len(buckets[3])} = 1000 √",
            f"加权闭环：1×{len(buckets[1])} + 2×{len(buckets[2])} + 3×{len(buckets[3])} = {result['weighted_total']}注（三组生成注数合计）√",
            section_text("百十/百个/十个三组合并去重", union),
            section_text("未入选组合（出现0次）", not_selected),
        ])
        for k in (1, 2, 3):
            out.append(section_text(f"出现{k}次", buckets[k]))

        exports = {
            f"{mother}_百十百个十个_合并去重_{len(union)}注": union,
            f"{mother}_未入选组合_{len(not_selected)}注": not_selected,
            f"{mother}_百个百十十个_出现1次_{len(buckets[1])}注": buckets[1],
            f"{mother}_百个百十十个_出现2次_{len(buckets[2])}注": buckets[2],
            f"{mother}_百个百十十个_出现3次_{len(buckets[3])}注": buckets[3],
        }
        self.result.text = "\n".join(out)
        self.set_exports(**exports)


    def do_18(self):
        """将三位组选号码展开为所有不同的直选排列，并合并去重。

        专用解析：兼容普通空格、多个空格、换行、Tab、逗号、中文标点，
        也兼容剪贴板把号码连在一起（例如 012013014）的情况。
        不改变其他功能共用的 parse_numbers 规则。
        """
        raw_text = self.input1.text or ""
        # 全角数字转半角，避免从部分中文输入法/网页复制后无法识别。
        trans = str.maketrans("０１２３４５６７８９", "0123456789")
        normalized = raw_text.translate(trans)
        groups = set()
        for token in re.findall(r"\d+", normalized):
            if len(token) == 3:
                groups.add(token)
            elif len(token) > 3 and len(token) % 3 == 0:
                # 有些来源复制后会丢失数字之间的空格，按连续三位分组。
                groups.update(token[i:i + 3] for i in range(0, len(token), 3))

        # 附件为可选输入；若同时填写文本与附件，两边号码合并后再去重。
        if self.file_single:
            groups.update(parse_numbers("\n".join(self.read_file(self.file_single))))

        groups = sorted(groups)
        if not groups:
            self.result.text = (
                "没有识别到有效的三位组选号码。\n"
                "请直接输入三位号码（例如123 456），或选择包含三位号码的TXT附件。"
            )
            return

        merged = set()
        expanded_total = 0
        details = []
        for group in groups:
            # set()确保像112、111这样的组选只生成不重复的直选排列。
            directs = sorted({"".join(p) for p in permutations(group, 3)})
            expanded_total += len(directs)
            merged.update(directs)
            details.append(f"{group}：{len(directs)}注")

        merged = sorted(merged)
        overlap_removed = expanded_total - len(merged)
        self.result.text = "\n".join([
            "转换规则：每组三位组选号码展开为所有不同的数字位置排列；重复数字不重复生成。",
            f"有效组选：{len(groups)} 组",
            f"逐组展开直选合计（未跨组选去重）：{expanded_total} 注",
            f"跨组选重复并去重：{overlap_removed} 注",
            f"最终直选合并去重：{len(merged)} 注",
            "各组选展开数量：" + "；".join(details),
            section_text("直选合并去重结果", merged),
        ])
        self.set_exports(**{
            f"组选拆直选_合并去重_{len(merged)}注": merged,
        })


    def do_19(self):
        """一次输入三位组合，按口径1规则分别生成5份独立全量TXT结果。"""
        mother = (self.input1.text or "").strip()
        if not re.fullmatch(r"[0-9]{3}", mother):
            self.result.text = "请输入一个完整的3位组合，例如：525。"
            return

        rules = [
            f"{mother}百十",
            f"{mother}百个",
            f"{mother}十个",
            f"{mother}大小十个奇偶百十",
            f"{mother}大小百十奇偶十个",
        ]
        exports = {}
        summary_lines = [
            f"输入三位组合：{mother}",
            "已按口径1正常取号规则分别完成以下5项；每项单独保存为TXT。",
            "TXT内容：仅三位数字组合，升序排列，每行10注；不拆分二同、三同、三不同。",
            "",
        ]

        for rule in rules:
            parsed, error = parse_koujing1(rule)
            if error or parsed is None:
                self.result.text = f"规则解析失败：{rule}；{error or '未知格式'}"
                return

            result = run_koujing1_normal(
                parsed["mother"], parsed["size_pos"], parsed["parity_pos"]
            )
            full = sorted(set(result["full"]))
            # 文件名区分五个独立操作；文件内容只由纯三位组合组成。
            short_rule = rule[len(mother):]
            filename = f"{mother}_{short_rule}_全量{len(full)}注"
            exports[filename] = full
            summary_lines.append(f"{rule}：全量 {len(full)} 注")

        self.result.text = "\n".join(summary_lines)
        self.set_exports(**exports)


    def do_20(self):
        """六种单项形态分别按口径1正常规则取号，不混合大小和奇偶。"""
        lines = [line.strip() for line in (self.input1.text or "").splitlines() if line.strip()]
        if not lines:
            self.result.text = "请先输入三位母号并选择至少一个单项形态。"
            return

        exports = {}
        output = [
            "口径1单项大小/奇偶形态取号",
            "每个选项独立计算；未选择的另一种形态不参与筛选。",
            "全量组合按升序排列。",
            "",
        ]
        seen_rules = set()

        for line in lines:
            parsed, error = parse_koujing1(line)
            if error or not parsed:
                output.append(f"{line}：条件无法识别（{error or '未知格式'}）")
                continue

            # 该功能只允许恰好一个维度：大小或奇偶二选一。
            has_size = bool(parsed["size_pos"])
            has_parity = bool(parsed["parity_pos"])
            if has_size == has_parity:
                output.append(f"{line}：必须且只能选择大小或奇偶其中一项。")
                continue

            canonical = (parsed["mother"], "大小" if has_size else "奇偶", parsed["size_pos"] if has_size else parsed["parity_pos"])
            if canonical in seen_rules:
                continue
            seen_rules.add(canonical)

            result = run_koujing1_normal(
                parsed["mother"],
                parsed["size_pos"] if has_size else None,
                parsed["parity_pos"] if has_parity else None,
            )
            full = sorted(set(result["full"]))
            same23 = sorted(set(result["same23"]))
            different = sorted(set(result["different"]))
            if len(same23) + len(different) != len(full):
                self.result.text = f"{line}：结果闭环检查失败，已停止输出。"
                return

            kind = "大小" if has_size else "奇偶"
            pos = parsed["size_pos"] if has_size else parsed["parity_pos"]
            label = f"{parsed['mother']}{pos}{kind}"
            filename = f"{label}_全量{len(full)}注"
            exports[filename] = full
            output.append(f"【{label}】全量 {len(full)} 注；二同/三同 {len(same23)} 注；三不同 {len(different)} 注；闭环 {len(same23)}+{len(different)}={len(full)} √")

        if not exports:
            self.result.text = "\n".join(output + ["", "没有可用的单项形态条件，请检查输入。"])
            return

        output.append("")
        output.append("在下方结果列表中选择某一项，可单独查看或保存对应组合。")
        self.result.text = "\n".join(output)
        self.set_exports(**exports)



class NumberAnalysisApp(App):

    def build(self):
        self.title = "数字分析工具"
        return NumberAnalysisRoot()


if __name__ == "__main__":
    NumberAnalysisApp().run()
