/**
 * Regions and countries for the search-friendly pages (/regions/...).
 * `key` must match the subdivision keys in backend/main.py REGIONS.
 * `slug` is the readable part of the address, e.g. /regions/south-america/uruguay.
 */

export const SITE_URL = "https://regionalpulsenews.com";

export type CountryInfo = {
  key: string;
  slug: string;
  name: string;
};

export type RegionInfo = {
  key: string;
  name: string;
  description: string;
  /** "countries" or "states" (Mexico) */
  areaWord: string;
  sourceCount: number;
  countries: CountryInfo[];
};

export const REGIONS: Record<string, RegionInfo> = {
  "south-america": {
    key: "south-america",
    name: "South America",
    description:
      "English-language news coverage from South America. Translated headlines and summaries from established newspapers and news agencies across Argentina, Bolivia, Brazil, Chile, Colombia, Ecuador, Paraguay, Peru, Uruguay, and Venezuela.",
    areaWord: "countries",
    sourceCount: 25,
    countries: [
      { key: "ar", slug: "argentina", name: "Argentina" },
      { key: "bo", slug: "bolivia", name: "Bolivia" },
      { key: "br", slug: "brazil", name: "Brazil" },
      { key: "cl", slug: "chile", name: "Chile" },
      { key: "co", slug: "colombia", name: "Colombia" },
      { key: "ec", slug: "ecuador", name: "Ecuador" },
      { key: "py", slug: "paraguay", name: "Paraguay" },
      { key: "pe", slug: "peru", name: "Peru" },
      { key: "uy", slug: "uruguay", name: "Uruguay" },
      { key: "ve", slug: "venezuela", name: "Venezuela" },
    ],
  },
  mexico: {
    key: "mexico",
    name: "Mexico",
    description:
      "English-language news from Mexico. Translated headlines and summaries from major Mexican newspapers and news outlets covering CDMX, Estado de México, Guanajuato, Jalisco, Nuevo León, Oaxaca, and Yucatán.",
    areaWord: "states",
    sourceCount: 16,
    countries: [
      { key: "cdmx", slug: "cdmx", name: "Mexico City (CDMX)" },
      { key: "edomex", slug: "estado-de-mexico", name: "Estado de México" },
      { key: "guanajuato", slug: "guanajuato", name: "Guanajuato" },
      { key: "jalisco", slug: "jalisco", name: "Jalisco" },
      { key: "nuevo-leon", slug: "nuevo-leon", name: "Nuevo León" },
      { key: "oaxaca", slug: "oaxaca", name: "Oaxaca" },
      { key: "yucatan", slug: "yucatan", name: "Yucatán" },
    ],
  },
  "central-america": {
    key: "central-america",
    name: "Central America",
    description:
      "English-language news from Central America. Translated headlines from Belize, Costa Rica, El Salvador, Guatemala, Honduras, Nicaragua, and Panama.",
    areaWord: "countries",
    sourceCount: 21,
    countries: [
      { key: "bz", slug: "belize", name: "Belize" },
      { key: "cr", slug: "costa-rica", name: "Costa Rica" },
      { key: "sv", slug: "el-salvador", name: "El Salvador" },
      { key: "gt", slug: "guatemala", name: "Guatemala" },
      { key: "hn", slug: "honduras", name: "Honduras" },
      { key: "ni", slug: "nicaragua", name: "Nicaragua" },
      { key: "pa", slug: "panama", name: "Panama" },
    ],
  },
  europe: {
    key: "europe",
    name: "Europe",
    description:
      "English-language news from Southern Europe and the Mediterranean. Translated headlines and summaries from Croatia, Cyprus, France, Greece, Italy, Malta, Portugal, Spain, and Turkey.",
    areaWord: "countries",
    sourceCount: 46,
    countries: [
      { key: "hr", slug: "croatia", name: "Croatia" },
      { key: "cy", slug: "cyprus", name: "Cyprus" },
      { key: "fr", slug: "france", name: "France" },
      { key: "gr", slug: "greece", name: "Greece" },
      { key: "it", slug: "italy", name: "Italy" },
      { key: "mt", slug: "malta", name: "Malta" },
      { key: "pt", slug: "portugal", name: "Portugal" },
      { key: "es", slug: "spain", name: "Spain" },
      { key: "tr", slug: "turkey", name: "Turkey" },
    ],
  },
};

export function findCountry(regionKey: string, slug: string): CountryInfo | undefined {
  return REGIONS[regionKey]?.countries.find((c) => c.slug === slug);
}

export function countryPath(regionKey: string, slug: string): string {
  return `/regions/${regionKey}/${slug}`;
}
