# Agent Communication Standards Mapping (Lec 8)

AgentBazaar uses internal A2A messages (`app/a2a/messages.py`) and maps them to speech-act/FIPA-ACL style performatives.

## Performatives (speech acts)
- `REQUEST`: sender asks recipient to perform a task/capability (task routing, handoff/delegation).
- `INFORM`: agent returns result/knowledge.
- `FAILURE`: agent reports execution failure.
- `REFUSE`: broker refuses when no capable agent is available.
- `PROPOSE/AGREE` (extensible): available for negotiation/coordination workflows.

## Message fields
- `performative`: FIPA/speech-act label
- `protocol`: `agentbazaar-a2a/fipa-lite-v1`
- `conversation_id`, `in_reply_to`: coordination/threading
- `ontology`: `agentbazaar.capability`
- `language`: JSON content language
- `sender`, `recipient`, `task_id`, `payload`, `timestamp`

## KQML/FIPA note
This is a lightweight FIPA-ACL compatible metadata layer (not full KQML/FIPA network stack). It preserves AgentBazaar's existing broker routing while making communication semantics explicit for course alignment and trace/audit inspection.
