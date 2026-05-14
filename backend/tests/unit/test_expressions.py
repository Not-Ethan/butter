import pytest

from butter.forms.expressions import ExpressionError, evaluate


def _ctx(**kwargs):
    return kwargs


def test_literal_int():
    assert evaluate("42", _ctx()) == 42


def test_literal_string():
    assert evaluate("'hello'", _ctx()) == "hello"


def test_literal_list():
    assert evaluate("[1, 2, 3]", _ctx()) == [1, 2, 3]


def test_attribute_access():
    class O:
        pass
    o = O()
    o.x = 5
    assert evaluate("obj.x", _ctx(obj=o)) == 5


def test_nested_attribute_access():
    class A:
        pass
    a = A()
    a.b = A()
    a.b.c = 7
    assert evaluate("a.b.c", _ctx(a=a)) == 7


def test_dict_index_via_attribute():
    """For dict-like contexts: foo.bar works the same as foo['bar']."""
    assert evaluate("d.x", _ctx(d={"x": 1})) == 1


def test_subscript_access():
    assert evaluate("xs[0]", _ctx(xs=[10, 20, 30])) == 10


def test_comparison_lt():
    assert evaluate("year < 1978", _ctx(year=1972)) is True
    assert evaluate("year < 1978", _ctx(year=2020)) is False


def test_comparison_eq():
    assert evaluate("kind == 'sfr'", _ctx(kind="sfr")) is True


def test_in_operator_list():
    assert evaluate("county in ['Montgomery', 'PG']", _ctx(county="Montgomery")) is True


def test_and_or_not():
    assert evaluate("a and b", _ctx(a=True, b=False)) is False
    assert evaluate("a or b", _ctx(a=False, b=True)) is True
    assert evaluate("not a", _ctx(a=False)) is True


def test_compound_expression():
    assert (
        evaluate(
            "property.year_built < 1978 and property.county == 'Montgomery'",
            _ctx(property={"year_built": 1972, "county": "Montgomery"}),
        )
        is True
    )


def test_none_attribute_returns_none():
    """Missing attributes resolve to None (not an error) — selection rules
    must tolerate sparse Deals."""
    assert evaluate("missing.field", _ctx()) is None


def test_function_call_is_rejected():
    with pytest.raises(ExpressionError, match="not allowed"):
        evaluate("len(xs)", _ctx(xs=[1, 2]))


def test_dunder_access_is_rejected():
    class O:
        pass
    o = O()
    with pytest.raises(ExpressionError, match="not allowed"):
        evaluate("obj.__class__", _ctx(obj=o))


def test_dunder_subscript_key_is_rejected():
    """Defense in depth: even though Call is blocked, don't allow
    obj['__class__'] either."""
    with pytest.raises(ExpressionError, match="not allowed"):
        evaluate("obj['__class__']", _ctx(obj={"__class__": "x"}))


def test_arithmetic_on_none_returns_none_not_typeerror():
    """Sparse Deals: `property.year_built + 1` should not crash when
    year_built is missing."""
    assert evaluate("year + 1", _ctx(year=None)) is None
    assert evaluate("-year", _ctx(year=None)) is None


def test_import_is_rejected():
    with pytest.raises(ExpressionError):
        evaluate("__import__('os')", _ctx())


def test_syntax_error_surfaces_as_expression_error():
    with pytest.raises(ExpressionError, match="parse"):
        evaluate("year <", _ctx(year=1972))
