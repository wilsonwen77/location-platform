import { test } from "node:test";
import { strict as assert } from "node:assert";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const platform = resolve(here, "..", "..");

test("building CRUD contract is present in OpenAPI and generated clients", () => {
  const openapi = readFileSync(resolve(platform, "packages/contracts/openapi/base.yaml"), "utf8");
  const pythonModels = readFileSync(
    resolve(platform, "apps/api-host/src/api_host/generated/models.py"), "utf8");
  const tsModels = readFileSync(
    resolve(platform, "packages/api-client-ts/src/generated/models.ts"), "utf8");
  const pyErrors = readFileSync(
    resolve(platform, "apps/api-host/src/api_host/generated/errors.py"), "utf8");
  const tsErrors = readFileSync(
    resolve(platform, "packages/api-client-ts/src/generated/errors.ts"), "utf8");

  assert.match(openapi, /^  \/v1\/buildings:$/m);
  assert.match(openapi, /operationId: listBuildings/);
  assert.match(openapi, /operationId: createBuilding/);
  assert.match(openapi, /^  \/v1\/buildings\/\{buildingId\}:$/m);
  assert.match(openapi, /operationId: updateBuilding/);
  assert.match(openapi, /\$ref: '#\/components\/schemas\/BuildingPage'/);
  assert.match(openapi, /^    Building:$/m);
  assert.match(openapi, /^    BuildingPage:$/m);
  assert.match(openapi, /^    CreateBuildingRequest:$/m);
  assert.match(openapi, /^    UpdateBuildingRequest:$/m);
  assert.match(openapi, /row_version:/);
  assert.match(openapi, /If-Match/);
  assert.match(pythonModels, /class Base_Building\(TypedDict\):/);
  assert.match(pythonModels, /class Base_BuildingPage\(TypedDict\):/);
  assert.match(pythonModels, /class Base_CreateBuildingRequest\(TypedDict\):/);
  assert.match(pythonModels, /class Base_UpdateBuildingRequest\(TypedDict/);
  assert.match(tsModels, /export interface Base_Building /);
  assert.match(tsModels, /export interface Base_BuildingPage /);
  assert.match(tsModels, /export interface Base_CreateBuildingRequest /);
  assert.match(tsModels, /export interface Base_UpdateBuildingRequest /);
  assert.match(pyErrors, /PERMISSION_DENIED/);
  assert.match(pyErrors, /BUILDING_CODE_CONFLICT/);
  assert.match(tsErrors, /PERMISSION_DENIED/);
  assert.match(tsErrors, /BUILDING_CODE_CONFLICT/);
});
