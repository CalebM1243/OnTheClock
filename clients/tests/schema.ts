/**
 * A small checker of a JSON value against the backend's OpenAPI schemas
 * (api/), for the contract tests. Strict on purpose: every property of a
 * schema must be present and nothing else may be, because the generated types say
 * exactly that about what the server sends.
 */

type Schema = Record<string, unknown>;
const files = import.meta.glob<{ schemas: Record<string, Schema> }>("../api/*.json", {
  eager: true,
  import: "default",
});
const schemas: Record<string, Schema> = Object.assign(
  {},
  ...Object.values(files).map((file) => file.schemas),
);

export function problemsWith(value: unknown, schemaName: string): string[] {
  const problems: string[] = [];
  check(value, { $ref: `#/components/schemas/${schemaName}` }, schemaName, problems);
  return problems;
}

function check(value: unknown, schema: Schema, where: string, problems: string[]): void {
  if (problems.length > 20) return;
  if (typeof schema.$ref === "string") {
    const name = schema.$ref.replace("#/components/schemas/", "");
    const target = schemas[name];
    if (target === undefined) problems.push(`${where}: unknown schema ${name}`);
    else check(value, target, where, problems);
    return;
  }
  if (Array.isArray(schema.anyOf)) {
    const fits = (schema.anyOf as Schema[]).some((part) => {
      const found: string[] = [];
      check(value, part, where, found);
      return found.length === 0;
    });
    if (!fits)
      problems.push(
        `${where}: fits none of its alternatives (${JSON.stringify(value)?.slice(0, 60)})`,
      );
    return;
  }
  if (Array.isArray(schema.enum)) {
    if (!schema.enum.includes(value))
      problems.push(`${where}: ${JSON.stringify(value)} is not one of ${schema.enum.join(", ")}`);
    return;
  }
  switch (schema.type) {
    case "null":
      if (value !== null) problems.push(`${where}: expected null`);
      return;
    case "string":
      if (typeof value !== "string") problems.push(`${where}: expected a string`);
      return;
    case "boolean":
      if (typeof value !== "boolean") problems.push(`${where}: expected a boolean`);
      return;
    case "integer":
      if (!Number.isInteger(value)) problems.push(`${where}: expected a whole number`);
      return;
    case "number":
      if (typeof value !== "number" || !Number.isFinite(value))
        problems.push(`${where}: expected a number`);
      return;
    case "array": {
      if (!Array.isArray(value)) {
        problems.push(`${where}: expected a list`);
        return;
      }
      value.forEach((item, i) => check(item, schema.items as Schema, `${where}[${i}]`, problems));
      return;
    }
    case "object": {
      if (typeof value !== "object" || value === null || Array.isArray(value)) {
        problems.push(`${where}: expected an object`);
        return;
      }
      const object = value as Record<string, unknown>;
      if (schema.properties !== undefined) {
        const properties = schema.properties as Record<string, Schema>;
        for (const [key, property] of Object.entries(properties)) {
          if (!(key in object)) {
            // Left out while the setting it describes is off.
            if (!property["x-omitted"]) problems.push(`${where}.${key}: missing`);
          } else if (property["x-omitted"] && object[key] === null) {
            // Absent is how the server says "none" for such a field, never null (#1061).
            problems.push(`${where}.${key}: null, but the server leaves it out instead`);
          } else check(object[key], property, `${where}.${key}`, problems);
        }
        for (const key of Object.keys(object)) {
          if (!(key in properties)) problems.push(`${where}.${key}: not in the schema`);
        }
        return;
      }
      const values = schema.additionalProperties as Schema;
      const keys = schema.propertyNames as Schema | undefined;
      for (const [key, item] of Object.entries(object)) {
        if (keys !== undefined) check(key, keys, `${where} key ${key}`, problems);
        check(item, values, `${where}.${key}`, problems);
      }
      return;
    }
    default:
      problems.push(`${where}: schema not understood: ${JSON.stringify(schema).slice(0, 80)}`);
  }
}

/** The schema a channel message's body is held to. */
export function channelProblems(message: Record<string, unknown>): string[] {
  const { type, ...body } = message;
  switch (type) {
    case "live": {
      // The channel's own fields on top of the /live body (not in the OpenAPI document).
      const { takesHints, takesVisibility, beatSeconds, sentAt, ...draft } = body;
      return [
        ...(takesHints === true ? [] : ["takesHints: should be true"]),
        ...([undefined, true].includes(takesVisibility as boolean)
          ? []
          : ["takesVisibility: should be true"]),
        ...(sentAt === undefined ||
        (typeof sentAt === "string" && Number.isFinite(Date.parse(sentAt)))
          ? []
          : ["sentAt: should be a time"]),
        ...(typeof beatSeconds === "number" && beatSeconds > 0
          ? []
          : ["beatSeconds: should be a number of seconds"]),
        ...problemsWith(draft, "LiveDraft"),
      ];
    }
    case "availability":
      return [
        ...problemsWith(body.report, "AvailabilityReport"),
        ...Object.keys(body)
          .filter((key) => key !== "report")
          .map((key) => `${key}: not expected`),
      ];
    case "advice":
      return problemsWith(body, "ServedAdvice");
    case "unavailable":
    case "adviceUnavailable":
    case "busy":
    case "reportUnavailable":
      return typeof body.detail === "string" && Object.keys(body).length === 1 ? [] : ["detail"];
    case "block":
      return problemsWith(body, "AuctionBlockNow");
    case "report":
      return problemsWith(body, "ServedReport");
    default:
      return [`unknown type ${String(type)}`];
  }
}
