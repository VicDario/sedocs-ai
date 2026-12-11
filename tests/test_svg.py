"""Shared drawing primitives used by more than one diagram."""
from sedocs_ai import svg


def test_rounded_rect_is_white_with_the_given_corner_radius():
    shape = svg.rounded_rect(10, 20, 120, 60, radius=12)
    assert shape.startswith("<rect ") and 'x="10"' in shape and 'y="20"' in shape
    assert 'width="120"' in shape and 'height="60"' in shape and 'rx="12"' in shape and 'fill="white"' in shape


def test_diamond_has_four_points_around_its_centre():
    shape = svg.diamond(100, 50, 20)
    assert shape.startswith("<polygon ") and 'points="100,30 120,50 100,70 80,50"' in shape


def test_initial_node_is_one_filled_circle_and_final_node_is_a_ring_around_one():
    initial = svg.initial_node(40, 40)
    assert initial.count("<circle") == 1 and f'fill="{svg.STROKE}"' in initial
    final = svg.final_node(40, 40)
    assert final.count("<circle") == 2 and 'fill="white"' in final and f'fill="{svg.STROKE}"' in final


def test_stick_figure_is_a_head_and_four_lines_centred_on_y():
    figure = svg.stick_figure(200, 100)
    assert figure.count("<circle") == 1 and figure.count("<line") == 4
    assert f'cy="{svg.fx(100 - svg.ACTOR_HALF_H + svg.HEAD_R)}"' in figure


def test_drawn_width_follows_the_width_of_each_character():
    import pytest
    from sedocs_ai.svg import drawn_width, text_width
    assert drawn_width("i", 10) == pytest.approx(2.22) and drawn_width("W", 10) == pytest.approx(9.44)
    assert drawn_width("iii", 10) < drawn_width("mmm", 10)            # the estimate by count cannot tell them apart
    assert drawn_width("client_id", 17) < text_width("client_id", 17)
    assert drawn_width("", 17) == 0 and drawn_width("ñ日", 10) == pytest.approx(5.56 + 10)
