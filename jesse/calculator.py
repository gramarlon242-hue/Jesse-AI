"""Exact arithmetic for explicit calculations in chat."""

import ast
import operator
import re
from fractions import Fraction

OPERATIONS = {ast.Add: operator.add, ast.Sub: operator.sub,
              ast.Mult: operator.mul, ast.Div: operator.truediv}


def calculate(prompt):
    expression = re.sub(r"^(?:(?:hoeveel|wat) is|bereken(?: eens)?|reken)\s+", "", prompt.strip(), flags=re.I)
    expression = re.sub(r"\s+uit[?=]?$", "", expression, flags=re.I).rstrip(" ?=")
    expression = expression.translate(str.maketrans({"x": "*", "X": "*", "×": "*", "÷": "/", "−": "-", ",": "."}))
    if not re.fullmatch(r"[\d.\s()+*/-]{3,160}", expression) or "//" in expression or "**" in expression:
        return None

    def evaluate(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return Fraction(ast.get_source_segment(expression, node))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = evaluate(node.operand)
            return -value if isinstance(node.op, ast.USub) else value
        if isinstance(node, ast.BinOp) and type(node.op) in OPERATIONS:
            return OPERATIONS[type(node.op)](evaluate(node.left), evaluate(node.right))
        raise ValueError("Ongeldige som")

    try:
        syntax = ast.parse(expression, mode="eval").body
        if not any(isinstance(node, ast.BinOp) for node in ast.walk(syntax)):
            return None
        result = evaluate(syntax)
    except ZeroDivisionError:
        return "Delen door nul is niet gedefinieerd."
    except (SyntaxError, ValueError):
        return None

    def whole(number):
        return format(number, ",").replace(",", ".")

    if result.denominator == 1:
        return "De uitkomst is " + whole(result.numerator) + "."
    for places in range(1, 11):
        scaled = result * 10 ** places
        if scaled.denominator == 1:
            integer, remainder = divmod(abs(scaled.numerator), 10 ** places)
            sign = "-" if scaled < 0 else ""
            return f"De uitkomst is {sign}{whole(integer)},{remainder:0{places}d}."
    return f"De exacte uitkomst is {whole(result.numerator)}/{whole(result.denominator)}."
