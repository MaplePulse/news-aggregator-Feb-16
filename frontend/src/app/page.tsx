import HomeClient from "./HomeClient";
import CountryLinks from "./CountryLinks";

// The app itself runs in the browser (HomeClient). The country links are
// rendered here on the server so search engines can follow them.
export default function Home() {
  return <HomeClient countryLinks={<CountryLinks />} />;
}
