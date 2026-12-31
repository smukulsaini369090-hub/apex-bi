import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

import { CONTRACT_SCHEMAS, type ContractName } from "../src/index.ts";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const FIXTURES_DIR = path.resolve(__dirname, "../../fixtures");
const SCHEMAS_DIR = path.resolve(__dirname, "../../schemas");

interface FixtureCase {
  name: string;
  payload: unknown;
}

interface FixtureFile {
  contract: ContractName;
  valid: FixtureCase[];
  invalid: FixtureCase[];
}

describe("APEX BI canonical contract parity (Zod v4)", () => {
  it("has a fixture file and exported JSON schema for every canonical contract", () => {
    const indexRaw = readFileSync(path.join(SCHEMAS_DIR, "index.json"), "utf8");
    const indexJson = JSON.parse(indexRaw) as { contracts: Record<string, string> };
    const contractNames = Object.keys(CONTRACT_SCHEMAS).sort();
    const schemaNames = Object.keys(indexJson.contracts).sort();
    assert.deepEqual(contractNames, schemaNames);

    const fixtureFiles = readdirSync(FIXTURES_DIR)
      .filter((f) => f.endsWith(".json"))
      .map((f) => f.replace(/\.json$/, ""))
      .sort();
    assert.deepEqual(fixtureFiles, contractNames);
  });

  for (const [contractName, schema] of Object.entries(CONTRACT_SCHEMAS)) {
    const fixturePath = path.join(FIXTURES_DIR, `${contractName}.json`);
    it(`validates all valid and invalid fixtures for ${contractName}`, () => {
      const fixture = JSON.parse(readFileSync(fixturePath, "utf8")) as FixtureFile;
      assert.equal(fixture.contract, contractName);
      assert.ok(fixture.valid.length >= 1, `${contractName} requires >= 1 valid fixture`);
      assert.ok(fixture.invalid.length >= 1, `${contractName} requires >= 1 invalid fixture`);

      for (const item of fixture.valid) {
        const result = schema.safeParse(item.payload);
        assert.equal(
          result.success,
          true,
          `${contractName} valid case "${item.name}" failed: ${result.success ? "" : result.error.message}`,
        );
      }

      for (const item of fixture.invalid) {
        const result = schema.safeParse(item.payload);
        assert.equal(
          result.success,
          false,
          `${contractName} invalid case "${item.name}" unexpectedly passed Zod validation`,
        );
      }
    });
  }
});
