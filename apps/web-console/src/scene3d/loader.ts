import { validateScene3DAsset, type Scene3DAssetManifest } from "./asset-manifest.ts";

export type AssetFetcher = (url: string) => Promise<ArrayBuffer>;
export type AssetLoaderResult = { manifest: Scene3DAssetManifest; bytes: number; verified: false | "manifest-only" };
export const MAX_SCENE3D_ASSET_BYTES = 50 * 1024 * 1024;

export async function loadScene3DAsset(raw: unknown, fetcher: AssetFetcher): Promise<AssetLoaderResult> {
  const manifest = validateScene3DAsset(raw);
  if (manifest.bytes > MAX_SCENE3D_ASSET_BYTES) throw new Error("SCENE3D_ASSET_TOO_LARGE");
  const bytes = (await fetcher(manifest.url)).byteLength;
  if (bytes !== manifest.bytes) throw new Error("SCENE3D_ASSET_SIZE_MISMATCH");
  return { manifest, bytes, verified: "manifest-only" };
}
