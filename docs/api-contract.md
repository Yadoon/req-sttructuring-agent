# API Contract

## Missing Fields

`missing_fields` is the API-level list of unresolved requirement items returned by `/analyze`.

Each item uses the following normalized shape:

```json
{
  "path": "purchase.price",
  "reason": "请确认是否需要付费购买",
  "priority": "high"
}
```

Field meanings:

- `path`: the canonical missing field path
- `reason`: why this field is missing, or the suggested follow-up question
- `priority`: one of `high`, `medium`, or `low`

Notes:

- The API does not expose legacy variants like `name`, `ask`, `pitfall`, `field`, or `suggested_question` as the primary shape.
- Frontend code should render `path / reason / priority` directly.
- Internal structuring code still uses `MissingField`; the API wrapper exposes `MissingFieldResponse`.
