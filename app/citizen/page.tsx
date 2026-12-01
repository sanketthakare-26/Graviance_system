import type { Metadata } from "next";
import { ChatApp } from "@/components/citizen/ChatApp";

export const metadata: Metadata = { title: "तक्रार नोंदवा · PRATISAAD" };

export default function CitizenPage() {
  return <ChatApp />;
}
