// The 16 talukas of the sample Nanded district (same list as the backend's services/geo.py).
export const TALUKAS: { value: string; mr: string }[] = [
  { value: "Nanded", mr: "नांदेड" },
  { value: "Ardhapur", mr: "अर्धापूर" },
  { value: "Mudkhed", mr: "मुदखेड" },
  { value: "Bhokar", mr: "भोकर" },
  { value: "Biloli", mr: "बिलोली" },
  { value: "Degloor", mr: "देगलूर" },
  { value: "Kandhar", mr: "कंधार" },
  { value: "Loha", mr: "लोहा" },
  { value: "Naigaon", mr: "नायगाव" },
  { value: "Hadgaon", mr: "हदगाव" },
  { value: "Kinwat", mr: "किनवट" },
  { value: "Mahur", mr: "माहूर" },
  { value: "Dharmabad", mr: "धर्माबाद" },
  { value: "Umri", mr: "उमरी" },
  { value: "Himayatnagar", mr: "हिमायतनगर" },
  { value: "Mukhed", mr: "मुखेड" },
];

export function talukaLabel(value: string | null, lang: "mr" | "hi" | "en"): string {
  if (!value) return "—";
  const t = TALUKAS.find((x) => x.value === value);
  return t && lang !== "en" ? `${t.mr} (${t.value})` : value;
}
