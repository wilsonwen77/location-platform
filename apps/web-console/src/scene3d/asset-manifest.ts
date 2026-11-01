export type Scene3DAssetManifest = { assetId: string; url: string; sha256: string; bytes: number };

export function validateScene3DAsset(value: unknown): Scene3DAssetManifest {
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error("SCENE3D_ASSET_INVALID");
  const item = value as Record<string, unknown>;
  if (typeof item.assetId !== "string" || item.assetId.length === 0
      || typeof item.url !== "string" || !item.url.startsWith("/") || item.url.startsWith("//") || item.url.includes("\\") || item.url.includes("..") || item.url.includes("?")
      || typeof item.sha256 !== "string" || !/^[a-f0-9]{64}$/i.test(item.sha256)
      || typeof item.bytes !== "number" || !Number.isInteger(item.bytes) || item.bytes <= 0) {
    throw new Error("SCENE3D_ASSET_INVALID");
  }
  return { assetId: item.assetId, url: item.url, sha256: item.sha256, bytes: item.bytes };
}
