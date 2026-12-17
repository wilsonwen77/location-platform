import { Config } from "@remotion/cli/config";

Config.setVideoImageFormat("jpeg");
Config.setConcurrency(2);
Config.setCodec("h264");
Config.setPixelFormat("yuv420p");
Config.setEntryPoint("./src/index.ts");
