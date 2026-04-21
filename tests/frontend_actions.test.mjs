import test from "node:test";
import assert from "node:assert/strict";

import { getSessionActionEntry } from "../frontend/actions.js";

test("getSessionActionEntry returns the confirm requirement action mapping", () => {
  assert.deepEqual(getSessionActionEntry("confirm-requirement"), ["confirming requirement...", "requirement confirmed"]);
});
