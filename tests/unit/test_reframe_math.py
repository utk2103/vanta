from __future__ import annotations

from app.services.faces import FaceSample
from app.services.reframe import crop_box, crop_expr, shot_offsets


def face(t: float, *, eye_x: float = 360, eye_y: float = 500) -> FaceSample:
    return FaceSample(t=t, x=0, y=0, w=100, h=100, eye_x=eye_x, eye_y=eye_y)


def test_crop_box() -> None:
    assert crop_box(720, 1280, "1:1") == (720, 720, "y")
    assert crop_box(1920, 1080, "9:16") == (606, 1080, "x")
    assert crop_box(720, 1280, "9:16") == (720, 1280, "y")
    assert crop_box(721, 1281, "1:1") == (720, 720, "y")
    assert crop_box(1921, 1081, "9:16") == (608, 1080, "x")


def test_shot_offsets_per_shot_median() -> None:
    faces = [face(0.5, eye_y=500), face(3.0, eye_y=300)]
    assert shot_offsets([2.0], faces, crop_w=720, crop_h=720, src_w=720, src_h=1280, axis="y") == [212, 12]


def test_shot_offsets_clamps_and_rounds_down_to_even() -> None:
    faces = [face(0.1, eye_y=100), face(1.0, eye_y=2000), face(2.0, eye_y=591)]
    # 100-288 -> 0; 2000-288 -> 560; 591-288=303 -> 302
    assert shot_offsets([0.5, 1.5], faces, crop_w=720, crop_h=720, src_w=720, src_h=1280, axis="y") == [0, 560, 302]


def test_shot_without_faces_uses_video_median() -> None:
    faces = [face(0.5, eye_y=400), face(1.0, eye_y=500), face(6.0, eye_y=600)]
    # offsets 112, 212, 312; video median 212
    assert shot_offsets([2.0, 4.0], faces, crop_w=720, crop_h=720, src_w=720, src_h=1280, axis="y") == [162, 212, 312]


def test_no_faces_gives_centre() -> None:
    assert shot_offsets([1.0], [], crop_w=720, crop_h=720, src_w=720, src_h=1280, axis="y") == [280, 280]
    # (1920-606)//2 = 657 -> 656
    assert shot_offsets([], [], crop_w=606, crop_h=1080, src_w=1920, src_h=1080, axis="x") == [656]


def test_x_axis_centres_eyes() -> None:
    faces = [face(0.0, eye_x=1000), face(0.5, eye_x=1101)]
    # 1000-303=697, 1101-303=798, median 747.5 -> 746
    assert shot_offsets([], faces, crop_w=606, crop_h=1080, src_w=1920, src_h=1080, axis="x") == [746]


def test_crop_expr() -> None:
    assert crop_expr([], [100]) == "100"
    assert crop_expr([2.0, 5.5], [10, 20, 30]) == "if(lt(t,2.0),10,if(lt(t,5.5),20,30))"


def test_crop_expr_merges_equal_neighbours() -> None:
    assert crop_expr([1.0, 2.0, 3.0], [10, 10, 20, 20]) == "if(lt(t,2.0),10,20)"
    assert crop_expr([1.0], [7, 7]) == "7"


def test_crop_expr_balanced_tree_for_many_shots() -> None:
    cuts = [i / 10 for i in range(1, 300)]
    expr = crop_expr(cuts, [i * 2 for i in range(300)])
    depth = max_depth = 0
    for ch in expr:
        depth += ch == "("
        depth -= ch == ")"
        max_depth = max(max_depth, depth)
    assert max_depth < 40  # right-nested chain would be ~600 deep
