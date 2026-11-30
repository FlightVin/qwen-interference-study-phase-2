"""Companion task types for the negative-interference screen (owner 2026-11-30): prompts and graders.

Every grader returns (correct, extracted_answer) and follows the study's reward rule: 1 if the final
answer is correct and the response finished, else 0. Types:

  math          Math-Verify on the last \\boxed{} (ri.grading), as for the hard problems
  word_task     Reasoning Gym's own exact-match checker (ri.grading)
  mip           missing-premise math: gold is a math answer, or MIP_GOLD for an unanswerable problem
  table         table question: Math-Verify for numbers, else normalized exact match
  code_output   CRUXEval: the boxed value must equal the program's output (Python literal compare)
  code_tests    MBPP: the last ```python block must pass every test (run as user nobody, rlimits)
  ifeval        IFEval: every verifiable instruction followed (Google's strict checker)
"""

from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
import tempfile

from ri.config import PROMPT_PREFIX

MIP_GOLD = "insufficient information"
MIP_NOTE = ("If the problem does not give enough information to determine the answer, "
            f"put \\boxed{{\\text{{{MIP_GOLD}}}}} as your final answer.")
CODE_PROMPT = ("Write a Python function for the task below. Show your reasoning, then give the complete "
               "solution in one ```python code block at the end of your answer.")


def prompt_for(kind: str, item: dict) -> str:
    if kind in ("math", "table", "word_task"):
        return f"{PROMPT_PREFIX}\n\n{item['question']}"
    if kind == "mip":
        return f"{PROMPT_PREFIX} {MIP_NOTE}\n\n{item['question']}"
    if kind == "code_output":
        return (f"{PROMPT_PREFIX}\n\nWhat does the Python call `f({item['input']})` return for the function below? "
                f"Give the returned value exactly, as a Python literal.\n\n```python\n{item['code']}\n```")
    if kind == "code_tests":
        return f"{CODE_PROMPT}\n\n{item['question']}\n\nYour code should pass this test:\n{item['tests'][0]}"
    if kind == "ifeval":
        return item["question"]
    raise ValueError(kind)


# ---- answer normalization ----------------------------------------------------------------------
_WS = re.compile(r"\s+")


def _norm_text(s: str) -> str:
    from ri.grading import strip_format

    s = strip_format(s or "")
    s = s.replace("\\%", "%").replace("\\$", "$").replace("\\,", "").replace("~", " ")
    return _WS.sub(" ", s).strip().lower().rstrip(".")


def mip_says_insufficient(ans: str | None) -> bool:
    if not ans:
        return False
    s = _norm_text(ans)
    keys = ("insufficient", "not enough information", "cannot be determined", "can't be determined",
            "undetermined", "not determinable", "missing information", "indeterminate")
    return any(k in s for k in keys)


def table_correct(gold: str, ans: str | None) -> bool:
    from ri.grading import math_correct

    if not ans:
        return False
    if _norm_text(ans) == _norm_text(gold):
        return True
    return math_correct(gold, ans)


def _literal(s: str):
    s = s.strip()
    if s.startswith("```"):
        s = s.strip("`")
        s = s[len("python"):] if s.startswith("python") else s
    return ast.literal_eval(s.strip())


def code_output_correct(gold: str, ans: str | None) -> bool:
    """gold: repr of the true output (CRUXEval). ans: the boxed text."""
    if ans is None:
        return False
    from ri.grading import strip_format

    for cand in dict.fromkeys((ans, strip_format(ans), ans.replace("\\_", "_"), strip_format(ans).replace("\\_", "_"))):
        try:
            if _literal(cand) == _literal(gold) and type(_literal(cand)) is type(_literal(gold)):
                return True
        except Exception:
            pass
    try:   # a string output boxed without quotes
        g = _literal(gold)
        if isinstance(g, str) and strip_format(ans) == g:
            return True
    except Exception:
        pass
    return False


# ---- code execution (MBPP) ---------------------------------------------------------------------
_PY_BLOCK = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.S)


def last_code_block(text: str) -> str | None:
    blocks = _PY_BLOCK.findall(text or "")
    return blocks[-1] if blocks else None


def _sandbox():
    import resource

    resource.setrlimit(resource.RLIMIT_AS, (4 << 30, 4 << 30))
    resource.setrlimit(resource.RLIMIT_CPU, (10, 10))
    resource.setrlimit(resource.RLIMIT_FSIZE, (16 << 20, 16 << 20))
    os.setsid()
    if os.getuid() == 0:   # in the Modal container: drop to user nobody (cannot write to the volumes)
        os.setgroups([])
        os.setgid(65534)
        os.setuid(65534)


def run_tests(code: str, tests: list[str], imports: list[str], timeout: float = 10.0) -> bool:
    prog = "\n".join(imports) + "\n" + code + "\n\n" + "\n".join(tests) + "\n"
    with tempfile.TemporaryDirectory() as d:
        os.chmod(d, 0o777)
        path = os.path.join(d, "prog.py")
        with open(path, "w") as f:
            f.write(prog)
        os.chmod(path, 0o644)
        try:
            r = subprocess.run([sys.executable, "-I", path], cwd=d, capture_output=True, timeout=timeout,
                               env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": d}, preexec_fn=_sandbox)
            return r.returncode == 0
        except subprocess.TimeoutExpired:
            return False
        except Exception:
            return False


# ---- IFEval (Google's instruction_following_eval, strict) ----------------------------------------
def ifeval_correct(entry: dict, response: str) -> bool:
    from instruction_following_eval import instructions_registry

    for iid, kw in zip(entry["instruction_id_list"], entry["kwargs"]):
        inst = instructions_registry.INSTRUCTION_DICT[iid](iid)
        kw = {k: v for k, v in (kw or {}).items() if v is not None}
        inst.build_description(**kw)
        args = inst.get_instruction_args()
        if args and "prompt" in args:
            inst.build_description(prompt=entry["question"])
        if not (response.strip() and inst.check_following(response)):
            return False
    return True


def grade_task(grader: dict, text: str, truncated: bool) -> tuple[bool, str | None]:
    from ri.grading import last_boxed, math_correct

    t = grader["type"]
    if t == "code_tests":
        code = last_code_block(text)
        if truncated or not code:
            return False, None
        return run_tests(code, grader["tests"], grader.get("imports", [])), code[:200]
    if t == "ifeval":
        return (not truncated) and ifeval_correct(grader["entry"], text), None
    ans = last_boxed(text)
    if truncated:
        return False, ans
    if t == "mip":
        if grader["gold"] == MIP_GOLD:
            return mip_says_insufficient(ans), ans
        return (math_correct(grader["gold"], ans) and not mip_says_insufficient(ans)), ans
    if t == "table":
        return table_correct(grader["gold"], ans), ans
    if t == "code_output":
        return code_output_correct(grader["gold"], ans), ans
    raise ValueError(f"unknown grader type {t}")
