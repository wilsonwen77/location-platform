import { sceneCodes, getSceneConfig, type SceneCode, type SceneConfig } from "./model.ts";

export type SceneRoute = { path: string; scene: SceneConfig };

export function sceneRoutes(): SceneRoute[] {
  return sceneCodes.map((code) => ({ path: `/scene/${code}`, scene: getSceneConfig(code) }));
}

export function sceneFromPath(path: string): SceneCode | null {
  const code = path.replace(/^\/scene\//, "") as SceneCode;
  return sceneCodes.includes(code) ? code : null;
}
