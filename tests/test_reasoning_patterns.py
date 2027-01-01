import pytest
from app.reasoning import (
    normalize_pattern,
    planner_prompts,
    reflection_prompts,
    validate_planner_payload,
    validate_reflection_payload,
)
from app.prompts.registry import get_prompt_registry


def test_normalize_pattern_aliases():
    assert normalize_pattern('chain-of-thought') == 'cot'
    assert normalize_pattern('tree-of-thoughts') == 'tot'
    assert normalize_pattern('few-shot') == 'few_shot'
    assert normalize_pattern('one-shot') == 'one_shot'
    assert normalize_pattern('zero-shot') == 'zero_shot'
    assert normalize_pattern('REACT') == 'react'
    assert normalize_pattern('unknown', default='cot') == 'cot'


def test_planner_prompts_few_shot_includes_examples():
    system, user = planner_prompts(task='weather in lahore', pattern='few_shot', capabilities='{"GeocodeLocation":{}}', context='')
    assert 'Examples (format only)' in system
    assert '"reasoning_pattern":"few_shot"' in system
    assert '<untrusted_user_input>' in user
    assert '<retrieved_context>' in user


def test_planner_prompts_one_shot_and_zero_shot():
    sys_one, _ = planner_prompts(task='weather in lahore', pattern='one_shot', capabilities='{}', context='')
    assert 'Example (format only)' in sys_one
    sys_zero, _ = planner_prompts(task='weather in lahore', pattern='zero_shot', capabilities='{}', context='')
    assert 'Examples (format only)' not in sys_zero
    assert 'Example (format only)' not in sys_zero


def test_planner_prompts_tot_mentions_alternatives_and_boundary():
    system, _ = planner_prompts(task='x', pattern='tot', capabilities='{}', context='')
    assert 'alternative' in system.lower()
    assert 'SECURITY / BOUNDARIES' in system


def test_reflection_prompts_include_pattern_and_contract():
    system, user = reflection_prompts(task='t', answer='a', tool_results='r', pattern='cot')
    assert 'cot' in system.lower()
    assert 'reasoning_pattern' in user
    assert '<tool_results>' in user
    assert '"verdict":"ok|issue"' in user


def test_validate_planner_payload_accepts_and_filters():
    payload = {
        'reasoning_pattern': 'few_shot',
        'thought': 'ok',
        'alternatives': [],
        'subgoals': [
            {'capability': 'Known', 'description': 'd', 'intent': 'i', 'slots': {}, 'depends_on': [], 'branch': 'main'},
            {'capability': 'Unknown', 'description': 'drop me', 'intent': 'i', 'slots': {}},
        ],
    }
    out = validate_planner_payload(payload, allowed_capabilities={'Known'}, pattern='few_shot')
    assert out['reasoning_pattern'] == 'few_shot'
    assert [s['capability'] for s in out['subgoals']] == ['Known']


def test_validate_planner_payload_tolerant_shape():
    out = validate_planner_payload({'plan':[{'capability':'Known','description':'d'}]}, allowed_capabilities={'Known'}, pattern='react')
    assert out['subgoals'][0]['capability'] == 'Known'


def test_validate_planner_payload_rejects_empty():
    with pytest.raises(ValueError):
        validate_planner_payload({'reasoning_pattern':'react','thought':'x','subgoals':[]}, allowed_capabilities={'Known'})


def test_validate_reflection_payload_coerces():
    ok = validate_reflection_payload({'verdict':'pass','issue':'','confidence':2}, pattern='cot')
    assert ok['verdict'] == 'ok' and ok['confidence'] == 1.0
    bad = validate_reflection_payload('not ok because unsupported', pattern='react')
    assert bad['verdict'] == 'issue'
    assert bad['issue']


def test_registry_exposes_variants_and_prompt_ids():
    reg = get_prompt_registry()
    variants = reg.list_variants()
    assert 'one_shot' in variants['reasoning_patterns']
    assert 'planner' in variants['prompt_versions']
    s, u, meta = reg.direct_answer_prompts(task='hello', context='ctx')
    assert meta['prompt_id'] == 'direct_answer'
    assert '<untrusted_user_input>' in u
    assert 'SECURITY / BOUNDARIES' in s
