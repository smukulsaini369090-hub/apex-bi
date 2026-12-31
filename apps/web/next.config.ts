import path from "node:path";
import { fileURLToPath } from "node:url";
import type { NextConfig } from "next";

const currentDir = path.dirname(fileURLToPath(import.meta.url));

const nextConfig: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  transpilePackages: ["@apex-bi/contracts"],
  turbopack: {
    root: path.resolve(currentDir, "../.."),
  },
};

export default nextConfig;
