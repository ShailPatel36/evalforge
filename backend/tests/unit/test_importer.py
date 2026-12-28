import json

import pytest

from evalforge.datasets.importer import parse_cases


def test_excel_csv_imports():
    raw = '\ufeffcase_id,input,tags\r\nc1,"line one\nline two",billing|vip\r\n'.encode()
    p = parse_cases(raw, "csv")
    assert p.errors == [] and p.valid[0].case_id == "c1"
    assert p.valid[0].input == "line one\nline two"
    assert p.valid[0].tags == ["billing", "vip"]


def test_csv_json_columns():
    ctx = json.dumps([{"doc_id": "d1", "text": "t"}]).replace('"', '""')
    calls = json.dumps([{"name": "lookup", "arguments": {"id": 7}}]).replace('"', '""')
    raw = f'case_id,input,reference_context,expected_tool_calls,tags\nc1,hi,"{ctx}","{calls}","[""a""]"\n'
    c = parse_cases(raw.encode(), "csv").valid[0]
    assert c.reference_context[0].doc_id == "d1"
    assert c.expected_tool_calls is not None and c.expected_tool_calls[0].arguments == {"id": 7}
    assert c.tags == ["a"]


def test_blank_csv_cells_mean_not_given():
    c = parse_cases(b"case_id,input,expected_output,expected_tool_calls\nc1,hi,,\n", "csv").valid[0]
    assert c.expected_output is None and c.expected_tool_calls is None


def test_bad_json_in_a_csv_cell_names_the_field():
    p = parse_cases(b"case_id,input,metadata\nc1,hi,{oops\n", "csv")
    assert (p.errors[0].row, p.errors[0].field) == (1, "metadata")


def test_csv_row_with_too_many_cells_is_reported():
    p = parse_cases(b"case_id,input\nc1,hi,extra\nc2,ok\n", "csv")
    assert [e.row for e in p.errors] == [1] and [c.case_id for c in p.valid] == ["c2"]


def test_bad_rows_are_reported_and_good_rows_kept():
    p = parse_cases(b'{"case_id":"a","input":"hi"}\nnot json\n{"case_id":"b"}\n', "jsonl")
    assert [c.case_id for c in p.valid] == ["a"]
    assert [e.row for e in p.errors] == [2, 3]


def test_unicode_line_separator_inside_json_is_not_a_new_row():
    raw = json.dumps({"case_id": "a", "input": "x\u2028y"}, ensure_ascii=False).encode()
    p = parse_cases(raw, "jsonl")
    assert p.errors == [] and p.valid[0].input == "x\u2028y"


def test_duplicate_ids_are_flagged():
    raw = b'{"case_id":"a","input":"first"}\n{"case_id":"a","input":"second"}\n'
    p = parse_cases(raw, "jsonl")
    assert p.duplicates == ["a"]
    assert [c.input for c in p.valid] == ["first"]


def test_misspelled_field_is_an_error():
    p = parse_cases(b'{"case_id":"a","input":"hi","expected_ouput":"x"}', "jsonl")
    assert p.valid == [] and p.errors[0].field == "expected_ouput"


@pytest.mark.parametrize("raw", [b"", b"\n\n", "\ufeff".encode()])
def test_empty_file_is_an_error(raw):
    p = parse_cases(raw, "jsonl")
    assert p.valid == [] and [e.row for e in p.errors] == [0]


def test_file_that_is_not_utf8_is_an_error():
    p = parse_cases("case_id,input\nc1,café\n".encode("latin-1"), "csv")
    assert [e.row for e in p.errors] == [0]


def test_nul_character_is_reported_because_postgres_cannot_store_it():
    p = parse_cases(b'{"case_id":"a","input":"x\\u0000y"}', "jsonl")
    assert p.valid == [] and p.errors[0].row == 1


def test_broken_unicode_is_reported_because_postgres_cannot_store_it():
    p = parse_cases(b'{"case_id":"a","input":"x\\ud800y"}', "jsonl")
    assert p.valid == [] and p.errors[0].row == 1


@pytest.mark.parametrize("blank", [",", " , ", ",,,"])
def test_blank_rows_at_the_end_of_a_csv_are_skipped(blank):
    p = parse_cases(f"case_id,input\nc1,hi\n{blank}\n{blank}\n".encode(), "csv")
    assert p.errors == [] and len(p.valid) == 1


def test_blank_csv_rows_do_not_shift_row_numbers_or_hide_an_empty_file():
    p = parse_cases(b"case_id,input\n,\nc1,\n", "csv")
    assert [e.row for e in p.errors] == [2]
    assert "no cases" in parse_cases(b"case_id,input\n,\n", "csv").errors[0].message
