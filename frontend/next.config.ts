import type { NextConfig } from "next";

// One stamp per build, shown in the UI so it is always clear which build is being served.
const now = new Date();
const two = (value: number) => String(value).padStart(2, "0");
process.env.HIVER_BUILD ??= `${two(now.getMonth() + 1)}${two(now.getDate())}.${two(now.getHours())}${two(now.getMinutes())}`;

const nextConfig: NextConfig = {
  output: "standalone",
  // Lets a check build run while another server is using .next.
  distDir: process.env.NEXT_DIST_DIR || ".next",
  env: { NEXT_PUBLIC_BUILD: process.env.HIVER_BUILD },
  generateBuildId: () => `v4-${process.env.HIVER_BUILD}`,
  poweredByHeader: false,
  turbopack: { root: process.cwd() },
};

export default nextConfig;
