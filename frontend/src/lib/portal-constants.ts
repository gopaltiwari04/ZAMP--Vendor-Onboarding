import type { VendorFormPayload } from "./types";

export const EMPTY_PORTAL_FORM: VendorFormPayload = {
  legal_name: "",
  trade_name: null,
  entity_type: "corporation",
  jurisdiction: "US",
  eu_country_code: null,
  registered_address: "",
  contact_name: "",
  contact_email: "",
  tax_id: "",
  secondary_tax_id: null,
  bank_account_holder_name: "",
  bank_name: "",
  bank_routing_code: "",
  bank_account_number: "",
  gst_exempt: false,
  website_hp: "",
};

export const PORTAL_FILE_SLOTS = [
  {
    key: "tax_doc",
    title: "Tax Registration Document",
    hint: "IRS Form W-9, GST REG-06 / PAN Card, or EU VAT Certificate",
    required: true,
  },
  {
    key: "bank_doc",
    title: "Bank Verification Letter / Voided Cheque",
    hint: "Issued within the last 180 days (PDF, PNG, JPG, or WebP)",
    required: true,
  },
  {
    key: "compliance_doc",
    title: "Compliance / Insurance Certificate",
    hint: "Active ACORD 25 COI, ISO 9001/27001, or SOC 2 Certificate",
    required: true,
  },
  {
    key: "dba_doc",
    title: "DBA / Assumed Name Certificate (Optional)",
    hint: "Required if your business operates under a separate trade name",
    required: false,
  },
] as const;

export type PortalSlotKey = (typeof PORTAL_FILE_SLOTS)[number]["key"];

export const JURISDICTION_LABELS: Record<
  string,
  {
    taxLabel: string;
    taxPlaceholder: string;
    secondaryTaxLabel: string | null;
    routingLabel: string;
    routingPlaceholder: string;
    accountLabel: string;
  }
> = {
  US: {
    taxLabel: "Federal EIN (XX-XXXXXXX)",
    taxPlaceholder: "47-2910482",
    secondaryTaxLabel: null,
    routingLabel: "ABA Routing Number (9 digits)",
    routingPlaceholder: "021000021",
    accountLabel: "Bank Account Number",
  },
  IN: {
    taxLabel: "GSTIN (15-char) or PAN if Exempt",
    taxPlaceholder: "27AABCM4821D1Z5",
    secondaryTaxLabel: "Corporate / Proprietor PAN (10-char)",
    routingLabel: "IFSC Code (11-char)",
    routingPlaceholder: "HDFC0000240",
    accountLabel: "Bank Account Number",
  },
  EU: {
    taxLabel: "EU VAT Registration ID",
    taxPlaceholder: "DE294810294",
    secondaryTaxLabel: null,
    routingLabel: "BIC / SWIFT Code",
    routingPlaceholder: "DEUTDEFFXXX",
    accountLabel: "IBAN",
  },
};
