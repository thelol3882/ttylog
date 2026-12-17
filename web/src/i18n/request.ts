import { cookies } from "next/headers";
import { getRequestConfig } from "next-intl/server";
import { defaultLocale, hasLocale, LOCALE_COOKIE } from "./config";

const FEATURE_LOCALES = ["terminal", "notifications"] as const;
const WIDGET_LOCALES = ["terminal-screen"] as const;

async function loadAll<const T extends readonly string[]>(
  names: T,
  loader: (name: T[number]) => Promise<{ default: Record<string, unknown> }>,
) {
  return Object.fromEntries(
    await Promise.all(names.map(async (name) => [name, (await loader(name)).default])),
  );
}

export default getRequestConfig(async () => {
  const cookieStore = await cookies();
  const requested = cookieStore.get(LOCALE_COOKIE)?.value;
  const locale = hasLocale(requested) ? requested : defaultLocale;

  const common = (await import(`./messages/${locale}.json`)).default;
  const features = await loadAll(
    FEATURE_LOCALES,
    (name) => import(`../features/${name}/locales/${locale}.json`),
  );
  const widget = await loadAll(
    WIDGET_LOCALES,
    (name) => import(`../widgets/${name}/locales/${locale}.json`),
  );

  return {
    locale,
    messages: { ...common, ...features, widget },
    timeZone: "UTC",
  };
});
