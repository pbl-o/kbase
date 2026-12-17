// @15 CA11 @27 CA1 Tests de client/next.config.ts (docs/plans/specs/beta-1-0/15-app-wiring-beta-free.md). Sin red.
import { afterEach, describe, expect, it, vi } from "vitest";
import nextConfig from "../next.config";

type Rewrite = { source: string; destination: string };

async function rewrites(): Promise<Rewrite[]> {
  const fn = nextConfig.rewrites as unknown as () => Promise<Rewrite[]>;
  expect(typeof fn).toBe("function");
  return fn();
}

describe("@15 CA11 next.config: compress false and rewrites to KB_API_URL or localhost (empty = absent)", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("compress is false", () => {
    expect(nextConfig.compress).toBe(false);
  });

  // @27 CA1 lista de dos rewrites: /chat/stream y /v1/:path*
  it("KB_API_URL absent -> localhost:8000", async () => {
    vi.stubEnv("KB_API_URL", undefined as unknown as string);
    delete process.env.KB_API_URL;
    expect(await rewrites()).toEqual([
      {
        source: "/chat/stream",
        destination: "http://localhost:8000/chat/stream",
      },
      {
        source: "/v1/:path*",
        destination: "http://localhost:8000/v1/:path*",
      },
    ]);
  });

  // @27 CA1 lista de dos rewrites: /chat/stream y /v1/:path*
  it("KB_API_URL empty is treated as absent", async () => {
    vi.stubEnv("KB_API_URL", "");
    expect(await rewrites()).toEqual([
      {
        source: "/chat/stream",
        destination: "http://localhost:8000/chat/stream",
      },
      {
        source: "/v1/:path*",
        destination: "http://localhost:8000/v1/:path*",
      },
    ]);
  });

  // @27 CA1 renombrado y ajustado: lista de dos rewrites
  it("KB_API_URL set -> that base, only /chat/stream and /v1/* are rewritten", async () => {
    vi.stubEnv("KB_API_URL", "http://api:9000");
    const result = await rewrites();
    expect(result).toEqual([
      { source: "/chat/stream", destination: "http://api:9000/chat/stream" },
      { source: "/v1/:path*", destination: "http://api:9000/v1/:path*" },
    ]);
  });
});
