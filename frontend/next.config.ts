import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  turbopack: {
    // A stray package-lock.json in the user's home folder confuses root detection; pin it here.
    root: __dirname,
    // Tailwind CSS v4 via its Turbopack loader (this is how create-next-app set the project up).
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
