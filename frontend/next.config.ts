import type { NextConfig } from "next";

// `next build` writes plain files to ./out, which the Python server serves, so daily use needs one process only.
const dev = process.env.NODE_ENV === "development";
const config: NextConfig = dev
  ? { trailingSlash: true, skipTrailingSlashRedirect: true, rewrites: async () => [{ source: "/api/:path*", destination: "http://127.0.0.1:8787/api/:path*" }] }
  : { output: "export", trailingSlash: true, images: { unoptimized: true } };
export default config;
