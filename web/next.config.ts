import type { NextConfig } from "next";

// @15 CA11 local web -> API proxy; on the VPS Caddy routes /chat/stream
const nextConfig: NextConfig = {
  compress: false, // @15 CA11: keep SSE unbuffered in local dev (D4b)
  async rewrites() {
    const base = process.env.KB_API_URL || "http://localhost:8000"; // "" = absent (P7)
    return [{ source: "/chat/stream", destination: `${base}/chat/stream` }];
  },
};

export default nextConfig;
