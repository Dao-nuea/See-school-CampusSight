from app.services.markup import VisibleTextFilter, clean_visible_text


def test_visible_filter_strips_box_markers_from_split_chunks():
    stream = VisibleTextFilter()
    chunks = ["<|begin_of_box|>", "图书馆", " →", " ", "200", " 米", "<|end_of_box|>"]
    visible = "".join(stream.feed(chunk) for chunk in chunks) + stream.flush()
    assert visible == "图书馆 → 200 米"


def test_visible_filter_handles_a_marker_split_across_chunks():
    stream = VisibleTextFilter()
    visible = "".join(stream.feed(chunk) for chunk in ["<|begin_", "of_box|>你好", "<|end_of_", "box|>"])
    visible += stream.flush()
    assert visible == "你好"


def test_visible_filter_hides_think_blocks_but_keeps_answer():
    assert clean_visible_text("<think>这是推理</think><answer>连接成功</answer>") == "连接成功"
    assert clean_visible_text("正常文字<|begin_of_box|>结果<|end_of_box|>") == "正常文字结果"
