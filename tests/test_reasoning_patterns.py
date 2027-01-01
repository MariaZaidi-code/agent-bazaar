import pytest
from app.reasoning import normalize_pattern, planner_prompts, reflection_prompts

def test_normalize_pattern_aliases():
    assert normalize_pattern('chain-of-thought') == 'cot'
    assert normalize_pattern('tree-of-thoughts') == 'tot'
    assert normalize_pattern('few-shot') == 'few_shot'
    assert normalize_pattern('zero-shot') == 'zero_shot'
    assert normalize_pattern('REACT') == 'react'
    assert normalize_pattern('unknown', default='cot') == 'cot'

def test_planner_prompts_few_shot_includes_examples():
    system, user = planner_prompts(task='weather in lahore', pattern='few_shot', capabilities='{"GeocodeLocation":{}}', context='')
    assert 'Examples (format only)' in system
    assert '"reasoning_pattern":"few_shot"' in system
    assert 'few_shot' in user.lower()

def test_planner_prompts_zero_shot_has_no_examples():
    system, user = planner_prompts(task='weather in lahore', pattern='zero_shot', capabilities='{}', context='')
    assert 'Examples (format only)' not in system
    assert 'zero-shot' in system.lower() or 'zero_shot' in system.lower()

def test_planner_prompts_tot_mentions_alternatives():
    system, _ = planner_prompts(task='x', pattern='tot', capabilities='{}', context='')
    assert 'alternative' in system.lower()

def test_reflection_prompts_include_pattern():
    system, user = reflection_prompts(task='t', answer='a', tool_results='r', pattern='cot')
    assert 'cot' in system.lower()
    assert 'reasoning_pattern' in user
