import ast
from typing import Any


class ExpressionError(Exception):
    """Raised when an expression can't be parsed or contains a disallowed node."""


_ALLOWED_NODES = (
    ast.Expression,
    ast.BoolOp,
    ast.And,
    ast.Or,
    ast.UnaryOp,
    ast.Not,
    ast.Compare,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.In,
    ast.NotIn,
    ast.BinOp,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.Mod,
    ast.Constant,
    ast.Name,
    ast.Attribute,
    ast.Subscript,
    ast.List,
    ast.Tuple,
    ast.Load,
    ast.USub,
    ast.UAdd,
)


def evaluate(expression: str, context: dict[str, Any]) -> Any:
    """Evaluate a restricted-Python expression against a context dict.

    Allowed: literals, boolean and arithmetic ops, comparisons, `in`/`not in`,
    attribute and subscript access. Disallowed: function calls, imports,
    dunder attributes, list/dict comprehensions, lambdas.
    """
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise ExpressionError(f"could not parse expression: {expression!r}") from exc

    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_NODES):
            raise ExpressionError(
                f"node type {type(node).__name__} is not allowed in selection expressions"
            )
        if isinstance(node, ast.Attribute) and node.attr.startswith("_"):
            raise ExpressionError(f"dunder/private attribute access not allowed: {node.attr}")

    return _eval(tree.body, context)


def _eval(node: ast.AST, ctx: dict[str, Any]) -> Any:
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return ctx.get(node.id)
    if isinstance(node, ast.Attribute):
        target = _eval(node.value, ctx)
        return _resolve_attr(target, node.attr)
    if isinstance(node, ast.Subscript):
        target = _eval(node.value, ctx)
        key = _eval(node.slice, ctx)
        if isinstance(key, str) and key.startswith("_"):
            raise ExpressionError(f"dunder/private key access not allowed: {key}")
        try:
            return target[key]
        except (KeyError, IndexError, TypeError):
            return None
    if isinstance(node, ast.List | ast.Tuple):
        return [_eval(e, ctx) for e in node.elts]
    if isinstance(node, ast.BoolOp):
        if isinstance(node.op, ast.And):
            for v in node.values:
                if not _eval(v, ctx):
                    return False
            return True
        if isinstance(node.op, ast.Or):
            for v in node.values:
                if _eval(v, ctx):
                    return True
            return False
    if isinstance(node, ast.UnaryOp):
        operand = _eval(node.operand, ctx)
        try:
            if isinstance(node.op, ast.Not):
                return not operand
            if isinstance(node.op, ast.USub):
                return -operand
            if isinstance(node.op, ast.UAdd):
                return +operand
        except (TypeError, ValueError):
            return None
    if isinstance(node, ast.BinOp):
        left = _eval(node.left, ctx)
        right = _eval(node.right, ctx)
        try:
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Div):
                return left / right
            if isinstance(node.op, ast.Mod):
                return left % right
        except (TypeError, ValueError, ZeroDivisionError):
            return None
    if isinstance(node, ast.Compare):
        left = _eval(node.left, ctx)
        for op, comparator in zip(node.ops, node.comparators):
            right = _eval(comparator, ctx)
            if isinstance(op, ast.Eq):
                ok = left == right
            elif isinstance(op, ast.NotEq):
                ok = left != right
            elif isinstance(op, ast.Lt):
                ok = left is not None and right is not None and left < right
            elif isinstance(op, ast.LtE):
                ok = left is not None and right is not None and left <= right
            elif isinstance(op, ast.Gt):
                ok = left is not None and right is not None and left > right
            elif isinstance(op, ast.GtE):
                ok = left is not None and right is not None and left >= right
            elif isinstance(op, ast.In):
                ok = right is not None and left in right
            elif isinstance(op, ast.NotIn):
                ok = right is not None and left not in right
            else:
                raise ExpressionError(f"unsupported comparator: {type(op).__name__}")
            if not ok:
                return False
            left = right
        return True
    raise ExpressionError(f"unsupported node: {type(node).__name__}")


def _resolve_attr(target: Any, attr: str) -> Any:
    if target is None:
        return None
    if isinstance(target, dict):
        return target.get(attr)
    return getattr(target, attr, None)
