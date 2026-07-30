"use strict";

const path = require("node:path");

const projectRoot = __dirname;
const backendBundle = path.join(
  projectRoot,
  ".desktop-build",
  "backend",
  "GasHydrateBackend",
);

const canSignMac = Boolean(process.env.APPLE_SIGNING_IDENTITY);
const canNotarizeMac = Boolean(
  canSignMac &&
    process.env.APPLE_ID &&
    process.env.APPLE_ID_PASSWORD &&
    process.env.APPLE_TEAM_ID,
);

const squirrelConfig = {
  name: "GasHydrateAnalyzer",
  setupExe: "GasHydrateAnalyzerSetup.exe",
  authors: "Teplophysica",
  description: "Анализ и визуализация экспериментальных газогидратных данных",
};

if (
  process.env.WINDOWS_CERTIFICATE_FILE &&
  !process.env.WINDOWS_CERTIFICATE_PASSWORD
) {
  throw new Error(
    "WINDOWS_CERTIFICATE_PASSWORD is required when WINDOWS_CERTIFICATE_FILE is set",
  );
}

if (process.env.WINDOWS_CERTIFICATE_FILE) {
  squirrelConfig.certificateFile = path.resolve(
    projectRoot,
    process.env.WINDOWS_CERTIFICATE_FILE,
  );
  squirrelConfig.certificatePassword =
    process.env.WINDOWS_CERTIFICATE_PASSWORD || "";
}

module.exports = {
  packagerConfig: {
    name: "GasHydrate Analyzer",
    executableName: "GasHydrateAnalyzer",
    appBundleId: "ru.teplophysica.gashydrateanalyzer",
    appCategoryType: "public.app-category.education",
    asar: true,
    extraResource: [backendBundle],
    ignore: [
      /^\/\.desktop-build($|\/)/,
      /^\/\.venv($|\/)/,
      /^\/backend($|\/)/,
      /^\/frontend($|\/)/,
      /^\/out($|\/)/,
      /^\/desktop\/backend\.spec$/,
      /^\/docker-compose\.yml$/,
      /^\/pyproject\.toml$/,
      /^\/uv\.lock$/,
    ],
    osxSign: canSignMac
      ? {
          identity: process.env.APPLE_SIGNING_IDENTITY,
          hardenedRuntime: true,
        }
      : undefined,
    osxNotarize: canNotarizeMac
      ? {
          tool: "notarytool",
          appleId: process.env.APPLE_ID,
          appleIdPassword: process.env.APPLE_ID_PASSWORD,
          teamId: process.env.APPLE_TEAM_ID,
        }
      : undefined,
  },
  rebuildConfig: {},
  makers: [
    {
      name: "@electron-forge/maker-squirrel",
      config: squirrelConfig,
      platforms: ["win32"],
    },
    {
      name: "@electron-forge/maker-dmg",
      config: {
        format: "ULFO",
      },
      platforms: ["darwin"],
    },
    {
      name: "@electron-forge/maker-zip",
      config: {},
      platforms: ["darwin"],
    },
  ],
};
