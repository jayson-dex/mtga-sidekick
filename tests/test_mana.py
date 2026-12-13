from sidekick.mana import can_pay, cost_symbols, parse_cost, produced, symbols, unit_symbol

W, U, R, ANY = {"W"}, {"U"}, {"R"}, set("WUBRG")


def test_parse_cost():
    assert parse_cost("o2oUoU") == (2, [U, U])
    assert parse_cost("oXoR") == (0, [R])
    assert parse_cost("o1o(W/U)") == (1, [{"W", "U"}])


def test_symbols():
    assert symbols("oXo2oUo(W/B)") == ["X", "2", "U", "(W/B)"]
    assert cost_symbols((2, [U, {"B", "W"}])) == ["2", "U", "(W/B)"]
    assert cost_symbols((0, [U])) == ["U"]
    assert cost_symbols((0, [])) == ["0"]
    assert [unit_symbol(u) for u in (U, {"C"}, {"R", "W"}, ANY)] == ["U", "C", "(W/R)", "*"]


def test_can_pay():
    assert can_pay((1, [U]), [U, W])
    assert not can_pay((1, [U]), [U])           # too little mana
    assert not can_pay((0, [U]), [W, W])        # wrong color
    assert can_pay((0, [U, W]), [{"W", "U"}, U])  # dual must move over to W
    assert not can_pay((0, [U, U]), [ANY, W])


def test_produced():
    assert produced("{oT}: Add {oU} or {oR}.") == [{"U", "R"}]
    assert produced("{oT}: Add {oC}{oC}.") == [{"C"}, {"C"}]
    assert produced("{oT}: Add one mana of any color.") == [ANY]
