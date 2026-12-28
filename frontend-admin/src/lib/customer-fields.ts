import { useAuth } from "@/components/auth-provider";
import type { Field } from "@/components/kit";

export const ID_TYPES = ["NATIONAL_ID", "PASSPORT"];

export function useCustomerFields(): Field[] {
  const { ts } = useAuth();
  return [
    { name: "name_en", label: "Name in Latin letters" }, { name: "name_km", label: "Name in Khmer", optional: true }, { name: "date_of_birth", label: "Date of birth", type: "date", optional: true },
    { name: "id_type", label: "Identity document", type: "select", options: ID_TYPES.map((v) => ({ value: v, label: ts(v) })) }, { name: "id_number", label: "Identity number", optional: true },
    { name: "address", label: "Address", wide: true, optional: true }, { name: "emergency_name", label: "Emergency contact", optional: true, hint: "Not a guarantor" }, { name: "emergency_phone", label: "Emergency phone", optional: true },
  ];
}
