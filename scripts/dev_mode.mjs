export function devConfiguration(args, environment = process.env) {
  const demo = args.includes("--demo-data");
  const fireDemo = args.includes("--fire-demo-data");
  const localIngest = args.includes("--local-ingest");
  const mode = localIngest ? "local-ingest" : fireDemo ? "fire-demo" : demo ? "demo" : "local";
  const env = {
    ...environment,
    NEXT_DIST_DIR: environment.NEXT_DIST_DIR || ".next-dev",
    CONTEXT_SOURCE: demo || fireDemo ? "demo" : "live",
    TITANSKIES_DATA_DIR: demo || fireDemo ? "public/demo" : (environment.TITANSKIES_DATA_DIR || ".local/data"),
    TITANSKIES_CACHE_DIR: environment.TITANSKIES_CACHE_DIR || ".local/cache",
    NEXT_PUBLIC_CONTEXT_URL: demo || fireDemo ? "/demo/context/latest.json" : "/api/context-data",
    NEXT_PUBLIC_FIRE_URL: fireDemo ? "/demo/fire/latest.json" : (environment.NEXT_PUBLIC_FIRE_URL || "/api/fire-data"),
  };
  return { env, mode, watch: localIngest };
}
