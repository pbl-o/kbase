import type { NextConfig } from "next";

// @15 CA11 @27 CA1 local web -> API proxy (/chat/stream and /v1/*); on the VPS Caddy routes /chat/stream
const nextConfig: NextConfig = {
  compress: false, // @15 CA11: keep SSE unbuffered in local dev (D4b)
  async rewrites() {
    const base = process.env.KB_API_URL || "http://localhost:8000"; // "" = absent (P7)
    return [
      { source: "/chat/stream", destination: `${base}/chat/stream` },
      { source: "/v1/:path*", destination: `${base}/v1/:path*` }, // @27 CA1
    ];
  },
};

export default nextConfig;
