# requirement-field-mapping Specification

## Purpose
Define how legacy flat extraction fields map into the new structured requirement pipeline without treating `DerivedLogic` as a replacement for the original field.

## Mapping Principles
- `SourceFact` stores evidence-backed atomic statements.
- `DerivedLogic` stores rules inferred from one or more facts.
- `TestCase` stores executable scenarios derived from logic.
- One legacy field MAY participate in multiple layers.
- A field SHOULD be described by its role in each layer, not by a one-to-one replacement rule.

## Requirements

### Requirement: Three-layer field ownership SHALL be explicit
The system SHALL classify extracted information into three roles:
- `SourceFact` for verifiable original statements
- `DerivedLogic` for rules inferred from multiple facts
- `TestCase` for executable scenarios derived from logic

#### Scenario: time window extraction
- **WHEN** the source mentions `time.start` and `time.end`
- **THEN** the raw values SHALL be preserved as `SourceFact`
- **THEN** the active time window SHALL be summarized in `DerivedLogic`
- **THEN** boundary scenarios SHALL be generated in `TestCase`

#### Scenario: purchase quota extraction
- **WHEN** the source mentions `limit.per_user`
- **THEN** the field SHALL be retained as a fact
- **THEN** the quota rule SHALL be represented in `DerivedLogic`
- **THEN** over-limit cases SHALL be represented in `TestCase`

### Requirement: Mapping SHALL describe role, not replacement
Legacy fields SHALL not be described as one-to-one replacements for `DerivedLogic`. A field MAY contribute to multiple layers with different meanings.

#### Scenario: reward content
- **WHEN** the source mentions `reward.items`
- **THEN** the system SHALL treat it as a fact
- **THEN** the system SHALL also use it as rule input when building reward logic
- **THEN** the same field MAY be reused as test data for assertions

### Requirement: Prompt and protocol layers SHALL remain separated
The system SHALL keep LLM orchestration data separate from final document data.

#### Scenario: prompt context
- **WHEN** the engine prepares an LLM request
- **THEN** it SHALL use `PromptContext`
- **THEN** it SHALL carry `skill_spec`, `missing_fields`, `conversation_history`, and `similar_cases`
- **THEN** it SHALL NOT overwrite the final `RequirementDocument` with transient prompt-only state

### Requirement: Legacy compatibility SHALL be preserved during migration
The system SHALL continue to support flat extraction output for existing callers while moving the internal workflow to structured models.

#### Scenario: old caller support
- **WHEN** an existing caller still expects flat keys such as `activity.name` and `time.start`
- **THEN** the engine SHALL return a compatible flat representation
- **THEN** the engine MAY also keep the structured document internally

### Requirement: Documentation SHALL define migration order
The migration guide SHALL recommend the following order:
1. Preserve flat extraction output for compatibility
2. Build structured `RequirementDocument` internally
3. Make prompt generation consume protocol metadata
4. Gradually expose structured output to new callers

#### Scenario: migration sequence
- **WHEN** the team upgrades a skill definition
- **THEN** the skill SHALL first be normalized into protocol metadata
- **THEN** the prompt builder SHALL read the protocol metadata
- **THEN** the engine SHALL only then move callers to the structured output

## Field Mapping Table

### Atomic facts
These legacy fields SHOULD primarily enter `SourceFact`:

| Legacy field | Role in `SourceFact` | Role in `DerivedLogic` | Role in `TestCase` |
|---|---|---|---|
| `activity.name` | primary fact | supporting input | test subject |
| `activity.id` | primary fact | supporting input | optional trace target |
| `activity.version` | primary fact | supporting input | optional version boundary |
| `time.start` | primary fact | supporting input | boundary precondition |
| `time.end` | primary fact | supporting input | boundary precondition |
| `reward.items` | primary fact | supporting input | test data / assertion target |
| `reward.count` | primary fact | supporting input | test data / assertion target |
| `purchase.price` | primary fact | supporting input | optional assertion target |
| `entry.position` | primary fact | optional input | UI scenario reference |
| `entry.form` | primary fact | optional input | UI scenario reference |
| `art.ui` | primary fact | optional input | UI scenario reference |
| `art.effect` | primary fact | optional input | UI scenario reference |

### Rule inputs
These legacy fields SHOULD primarily participate in `DerivedLogic`:

| Legacy field | Role in `SourceFact` | Role in `DerivedLogic` | Role in `TestCase` |
|---|---|---|---|
| `time.daily_settle` | optional fact | primary rule input | optional scenario condition |
| `time.trigger_range` | optional fact | primary rule input | optional scenario condition |
| `trigger.level_range` | optional fact | primary rule input | boundary scenario condition |
| `trigger.rank_range` | optional fact | primary rule input | boundary scenario condition |
| `trigger.title_range` | optional fact | primary rule input | boundary scenario condition |
| `trigger.login_days` | optional fact | primary rule input | boundary scenario condition |
| `trigger.condition` | optional fact | primary rule input | scenario rule text |
| `reward.condition` | optional fact | primary rule input | assertion or exception condition |
| `reward.delivery` | optional fact | primary rule input | assertion or scenario condition |
| `reward.daily_limit` | optional fact | primary rule input | limit scenario condition |
| `reward.total_limit` | optional fact | primary rule input | limit scenario condition |
| `limit.per_user` | optional fact | primary rule input | limit scenario condition |
| `limit.target` | optional fact | primary rule input | targeted scenario condition |
| `limit.vip_level` | optional fact | primary rule input | VIP scenario condition |
| `rule.protect` | optional fact | primary rule input | exception scenario condition |
| `rule.buff` | optional fact | primary rule input | special rule scenario condition |
| `rule.free` | optional fact | primary rule input | special rule scenario condition |
| `rule.exclude` | optional fact | primary rule input | exclusion scenario condition |

### Test design inputs
These legacy fields SHOULD primarily influence `TestCase` construction:

| Legacy field | Role in `SourceFact` | Role in `DerivedLogic` | Role in `TestCase` |
|---|---|---|---|
| `preconditions` | optional fact | optional logic seed | primary precondition |
| `steps` | optional fact | optional logic seed | primary execution steps |
| `expected` | optional fact | optional logic seed | primary assertion intent |
| `priority` | optional fact | optional logic seed | primary test ordering |
| `type` | optional fact | optional logic seed | primary test category |
| `linked_logic_node` | optional fact | optional reference | primary link to logic |

## Migration Notes
- Keep the legacy flat payload in compatibility mode until all callers can consume `RequirementDocument`.
- Do not force every legacy field to become a direct `DerivedLogic` node.
- Use `SourceFact` to preserve evidence, then derive logic from grouped facts.
- Use `TestCase` for concrete executions, not as a dumping ground for extracted text.
