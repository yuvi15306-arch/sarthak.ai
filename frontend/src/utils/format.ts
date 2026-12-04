const inrFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

export function formatINR(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "₹0.00";
  const num = typeof value === "number" ? value : Number(String(value).replace(/,/g, ""));
  if (Number.isNaN(num)) return "₹0.00";
  return inrFormatter.format(num);
}

export function formatStatusLabel(status: string): string {
  return status.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function formatDateTimeIST(iso: string): string {
  try {
    return new Date(iso).toLocaleString("en-IN", {
      day: "2-digit",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

export const STANDARD_INDIAN_LEDGERS = [
  "Office & Operating Expenses",
  "Payment Gateway & SaaS Charges",
  "Software & Cloud Subscriptions",
  "Freight & Courier Charges",
  "Telephone & Internet Charges",
  "Legal & Professional Fees",
  "Raw Materials & Consumables",
  "Office Rent",
  "Electricity & Utilities",
  "Travelling & Conveyance",
  "Printing & Stationery",
  "Advertising & Marketing",
  "Repairs & Maintenance",
];
