import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

function layer(files, patterns, message) {
  return [
    {
      files: Array.isArray(files) ? files : [files],
      rules: {
        "no-restricted-imports": ["error", { patterns: [{ group: patterns, message }] }],
      },
    },
  ];
}

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  // Layers (sheber AGENTS.md): app -> widgets -> features -> shared.
  // Features never import each other; outside a feature only its index.ts is imported.
  ...layer("src/app/**", ["@/features", "@/features/*"], "Routes render a widget; compose features in src/widgets."),
  ...layer("src/widgets/**", ["@/features/*/*"], "Import a feature only through its index.ts."),
  ...layer("src/features/**", ["@/features", "@/features/*", "@/widgets", "@/widgets/*"], "A feature never imports another feature or a widget; inside a feature use relative imports."),
  ...layer(
    ["src/shared/**", "src/store/**", "src/i18n/**", "src/providers.tsx"],
    ["@/features", "@/features/*", "@/widgets", "@/widgets/*"],
    "shared has no domain logic and imports no feature or widget.",
  ),
  {
    files: ["src/**/*.{ts,tsx}"],
    ignores: ["src/shared/lib/dates.ts"],
    rules: {
      "no-restricted-syntax": [
        "error",
        {
          selector: "ImportDeclaration[source.value=/^dayjs(\\/|$)/]",
          message: "Use the helpers in @/shared/lib/dates.",
        },
        {
          selector: "NewExpression[callee.object.name='Intl'][callee.property.name='DateTimeFormat']",
          message: "Use the helpers in @/shared/lib/dates.",
        },
        {
          selector: "CallExpression[callee.property.name=/^toLocale(Date|Time)String$/]",
          message: "Use the helpers in @/shared/lib/dates.",
        },
      ],
    },
  },
  globalIgnores([
    ".next/**",
    "out/**",
    "build/**",
    "next-env.d.ts",
    "src/shared/auth/routes/**",
  ]),
]);

export default eslintConfig;
