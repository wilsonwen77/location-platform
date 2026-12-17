// FHIR R4 輕量 schema validator（PoC、純前端、無外部套件）
// 參考 HL7 FHIR R4 Location: https://www.hl7.org/fhir/R4/location.html
// 參考 HL7 FHIR R4 Bundle: https://www.hl7.org/fhir/R4/bundle.html
// Wilson 2026-12-17 批准選項 B：補 validator 殘留
import type { FhirBundle, FhirLocation } from "./fhirLocationExport";

export interface ValidationIssue {
  severity: "error" | "warning";
  path: string;
  code: "required" | "invalid-value" | "invalid-type" | "invalid-range";
  message: string;
}

export interface ValidationResult {
  valid: boolean;
  errors: ValidationIssue[];
  warnings: ValidationIssue[];
  summary: { total: number; errorCount: number; warningCount: number };
}

const VALID_STATUS = new Set(["active", "suspended", "inactive"]);

function validateLocation(loc: FhirLocation, path: string): ValidationIssue[] {
  const issues: ValidationIssue[] = [];

  if (loc.resourceType !== "Location") {
    issues.push({ severity: "error", path: `${path}.resourceType`, code: "invalid-value",
      message: `resourceType must be "Location", got "${loc.resourceType}"` });
  }
  if (!loc.id || typeof loc.id !== "string") {
    issues.push({ severity: "error", path: `${path}.id`, code: "required",
      message: "id is required and must be a string" });
  }
  if (!loc.status) {
    issues.push({ severity: "error", path: `${path}.status`, code: "required",
      message: "status is required" });
  } else if (!VALID_STATUS.has(loc.status)) {
    issues.push({ severity: "error", path: `${path}.status`, code: "invalid-value",
      message: `status must be one of ${[...VALID_STATUS].join("/")}, got "${loc.status}"` });
  }
  if (!loc.name || typeof loc.name !== "string" || loc.name.trim().length === 0) {
    issues.push({ severity: "error", path: `${path}.name`, code: "required",
      message: "name is required and must be non-empty string" });
  }

  if (loc.position) {
    const { longitude, latitude } = loc.position;
    if (typeof longitude !== "number" || !Number.isFinite(longitude)) {
      issues.push({ severity: "error", path: `${path}.position.longitude`, code: "invalid-type",
        message: "longitude must be a finite number" });
    } else if (longitude < -180 || longitude > 180) {
      issues.push({ severity: "error", path: `${path}.position.longitude`, code: "invalid-range",
        message: `longitude out of range [-180, 180]: ${longitude}` });
    }
    if (typeof latitude !== "number" || !Number.isFinite(latitude)) {
      issues.push({ severity: "error", path: `${path}.position.latitude`, code: "invalid-type",
        message: "latitude must be a finite number" });
    } else if (latitude < -90 || latitude > 90) {
      issues.push({ severity: "error", path: `${path}.position.latitude`, code: "invalid-range",
        message: `latitude out of range [-90, 90]: ${latitude}` });
    }
  } else {
    issues.push({ severity: "warning", path: `${path}.position`, code: "required",
      message: "position recommended for geographic Location resources" });
  }

  if (loc.type) {
    for (let i = 0; i < loc.type.length; i++) {
      const t = loc.type[i];
      if (!t.coding || t.coding.length === 0) {
        issues.push({ severity: "warning", path: `${path}.type[${i}].coding`, code: "required",
          message: "type.coding should have at least one coding" });
      } else {
        for (let j = 0; j < t.coding.length; j++) {
          const c = t.coding[j];
          if (!c.system) {
            issues.push({ severity: "warning", path: `${path}.type[${i}].coding[${j}].system`, code: "required",
              message: "coding.system is recommended" });
          }
          if (!c.code) {
            issues.push({ severity: "error", path: `${path}.type[${i}].coding[${j}].code`, code: "required",
              message: "coding.code is required when coding is present" });
          }
        }
      }
    }
  }

  return issues;
}

export function validateFhirLocation(loc: FhirLocation): ValidationResult {
  const issues = validateLocation(loc, "Location");
  const errors = issues.filter((i) => i.severity === "error");
  const warnings = issues.filter((i) => i.severity === "warning");
  return {
    valid: errors.length === 0,
    errors,
    warnings,
    summary: { total: issues.length, errorCount: errors.length, warningCount: warnings.length },
  };
}

export function validateFhirBundle(bundle: FhirBundle): ValidationResult {
  const issues: ValidationIssue[] = [];

  if (bundle.resourceType !== "Bundle") {
    issues.push({ severity: "error", path: "Bundle.resourceType", code: "invalid-value",
      message: `resourceType must be "Bundle", got "${bundle.resourceType}"` });
  }
  if (bundle.type !== "collection") {
    issues.push({ severity: "error", path: "Bundle.type", code: "invalid-value",
      message: `expected type "collection", got "${bundle.type}"` });
  }
  if (!bundle.timestamp || Number.isNaN(Date.parse(bundle.timestamp))) {
    issues.push({ severity: "error", path: "Bundle.timestamp", code: "invalid-value",
      message: "timestamp must be a valid ISO-8601 string" });
  }
  if (typeof bundle.total !== "number" || bundle.total < 0) {
    issues.push({ severity: "error", path: "Bundle.total", code: "invalid-type",
      message: "total must be a non-negative number" });
  } else if (bundle.entry && bundle.total !== bundle.entry.length) {
    issues.push({ severity: "warning", path: "Bundle.total", code: "invalid-value",
      message: `total (${bundle.total}) !== entry.length (${bundle.entry.length})` });
  }

  if (!bundle.entry || !Array.isArray(bundle.entry)) {
    issues.push({ severity: "error", path: "Bundle.entry", code: "required",
      message: "entry must be an array" });
  } else {
    for (let i = 0; i < bundle.entry.length; i++) {
      const e = bundle.entry[i];
      if (!e.fullUrl) {
        issues.push({ severity: "warning", path: `Bundle.entry[${i}].fullUrl`, code: "required",
          message: "fullUrl is recommended for collection entries" });
      }
      if (!e.resource) {
        issues.push({ severity: "error", path: `Bundle.entry[${i}].resource`, code: "required",
          message: "entry.resource is required" });
      } else {
        issues.push(...validateLocation(e.resource, `Bundle.entry[${i}].resource`));
      }
    }
  }

  const errors = issues.filter((i) => i.severity === "error");
  const warnings = issues.filter((i) => i.severity === "warning");
  return {
    valid: errors.length === 0,
    errors,
    warnings,
    summary: { total: issues.length, errorCount: errors.length, warningCount: warnings.length },
  };
}
