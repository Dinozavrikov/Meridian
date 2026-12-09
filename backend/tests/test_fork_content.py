"""The fields that count as the authored content of a record: the same ones the undo of an edit treats as plain content,
and a hash that reacts to an edit but not to a recalculated column."""
from app.models.entities import Hypothesis
from app.services.fork_content import CONTENT_FIELDS, content_hash
from app.services.undo import UNDOABLE_FIELDS


def test_content_fields_are_the_ones_an_edit_may_undo_without_side_effects():
    for etype, fields in CONTENT_FIELDS.items():
        assert set(fields) <= UNDOABLE_FIELDS[etype], (etype, set(fields) - UNDOABLE_FIELDS[etype])


def test_the_hash_reacts_to_an_edit_and_not_to_recalculated_columns():
    h = Hypothesis(name="a", description="b", falsification_criteria="c")
    before = content_hash(h)
    h.maturity, h.evidence_signal, h.stability = 3, 0.4, 2
    assert content_hash(h) == before
    h.description = "changed"
    assert content_hash(h) != before


def test_what_is_not_a_record_has_no_content_hash():
    assert content_hash(object()) is None
