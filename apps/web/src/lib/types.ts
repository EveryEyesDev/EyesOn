// Shape of the data coming from the backend (see
// services/core/app/auth/schemas.py).

export type Role = "admin" | "amministrazione" | "operatore";

export type ProformaStatus = "bozza" | "emesso" | "pagato" | "fatturato" | "annullato";

export const PROFORMA_STATUS_LABELS: Record<ProformaStatus, string> = {
  bozza: "Bozza",
  emesso: "Emesso su FIC",
  pagato: "Pagato",
  fatturato: "Fatturato",
  annullato: "Annullato",
};

export type Proforma = {
  id: number;
  contract_id: number;
  operator_name: string;
  shopping_center: string;
  status: ProformaStatus;
  description: string;
  issue_date: string;
  due_date: string;
  amount_net: string;
  vat_rate: string;
  amount_gross: string;
  fic_number: string | null;
  paid_on: string | null;
  // Already collected from the bank statement (ADR-0009): less than the total =
  // deposit.
  paid_amount: string;
};

// What would go to Fatture in Cloud when pressing "Emetti" (ADR-0006).
export type ProformaPreview = {
  proforma: Proforma;
  contract_status: ContractStatus;
  customer: { id: number; name: string; vat_number: string | null; tax_code: string | null } | null;
  amount_vat: string;
  notes: string;
  // Demo contract: issuing is simulated, no Fatture in Cloud.
  demo: boolean;
  fic_connected: boolean;
  // Why it cannot be issued yet; empty if everything is ready.
  problems: string[];
};

export type ProformaSettings = {
  vat_rate: string;
  fic_vat_id: number;
  payment_days: number;
  line_template: string;
  notes: string;
};

export const ROLE_LABELS: Record<Role, string> = {
  admin: "Admin",
  amministrazione: "Amministrazione",
  operatore: "Operatore",
};

export type User = {
  id: number;
  email: string;
  name: string;
  role: Role;
  must_change_password: boolean;
  totp_enabled: boolean;
  is_active: boolean;
};

export type SyncRun = {
  year: number;
  started_at: string;
  finished_at: string | null;
  status: "running" | "ok" | "error";
  documents: number;
  error: string | null;
};

export type FicStatus = {
  configured: boolean;
  connected: boolean;
  company_id: number | null;
  company_name: string | null;
  companies: { id: number; name: string }[];
  connected_at: string | null;
  last_sync: SyncRun | null;
};

export type FicDocument = {
  id: number;
  direction: "issued" | "received";
  doc_type: string;
  number: string | null;
  document_date: string;
  counterparty: string | null;
  amount_net: string;
  amount_vat: string;
  amount_gross: string;
  description: string | null;
};

export type DocumentPage = {
  documents: FicDocument[];
  total_count: number;
  total_net: string;
  total_gross: string;
};

export type AuditEntry = {
  id: number;
  created_at: string;
  action: string;
  user_email: string | null;
  ip: string | null;
  details: Record<string, unknown>;
};

export type Counterparty = { id: number; name: string; is_supplier: boolean; vat_number: string | null };

// Client/supplier rule (ADR-0007): the center, or "Spese generali".
export type CounterpartyRule = { id: number; counterparty: string; shopping_center: string; year: number | null };

export type Center = {
  id: number;
  name: string;
  city: string | null;
  keywords: string;
  supplier_id: number | null;
  supplier_name: string | null;
  is_active: boolean;
  contracts: number;
};

export type ContractKind = "fisso" | "spot" | "mercatino";
export type ContractStatus = "bozza" | "da_firmare" | "firmato" | "annullato";
export type Pricing = "settimanale" | "a_corpo";

export const KIND_LABELS: Record<ContractKind, string> = {
  fisso: "Fisso",
  spot: "Spot",
  mercatino: "Mercatino",
};

export const STATUS_LABELS: Record<ContractStatus, string> = {
  bozza: "Bozza",
  da_firmare: "In firma",
  firmato: "Firmato",
  annullato: "Annullato",
};

// E-signature (YouSign, ADR-0010).
export type SignatureStatus = "inviata" | "firmata" | "rifiutata" | "scaduta" | "annullata";

export const SIGNATURE_LABELS: Record<SignatureStatus, string> = {
  inviata: "In attesa della firma",
  firmata: "Firmato",
  rifiutata: "Rifiutato da chi doveva firmare",
  scaduta: "Scaduto senza firma",
  annullata: "Invio annullato",
};

export type Signature = {
  status: SignatureStatus;
  signer_email: string;
  sent_at: string;
  completed_at: string | null;
  has_signed_pdf: boolean;
};

export type YousignStatus = { configured: boolean; sandbox: boolean };

export type Period = {
  id?: number;
  label: string;
  weeks: string;
  pricing: Pricing;
  purchase_price: string;
  sale_price: string;
  is_christmas: boolean;
};

export type Totals = {
  weeks: string;
  cost: string;
  sale: string;
  margin: string;
  christmas_extra: string;
};

export type Contract = {
  id: number;
  shopping_center_id: number;
  shopping_center: string;
  operator_name: string;
  operator_email: string | null;
  client_id: number | null;
  // The name of the linked FIC client (ADR-0024).
  client_name: string | null;
  kind: ContractKind;
  status: ContractStatus;
  location: string | null;
  start_date: string;
  end_date: string;
  template_id: number | null;
  notes: string | null;
  temporary: boolean;
  periods: Period[];
  totals: Totals;
};

export type ContractTemplate = { id: number; name: string; body: string };
// A template placeholder: written as [label] in the text (ADR-0024).
export type Placeholder = { key: string; label: string; description: string };

export type ForecastRow = {
  shopping_center_id: number;
  shopping_center: string;
  contracts: number;
  totals: Totals;
};

export type Compare = "anno" | "precedente" | "nessuno";

// The numbers of a period, compared with another one (ADR-0021). The
// "previous_..." fields are empty (null) without a comparison.
export type DashboardData = {
  start: string;
  end: string;
  compare: Compare;
  compare_start: string | null;
  compare_end: string | null;
  // Years of the period or the comparison never imported from FIC.
  missing_years: number[];
  kpi: {
    revenue: string;
    // Purchase invoices plus fixed costs (ADR-0022).
    cost: string;
    fixed_cost: string;
    margin: string;
    unattributed_revenue: string;
    unattributed_cost: string;
    // Recharges, services and fees: kept apart, outside the margins (ADR-0007).
    other_revenue: string;
    other_cost: string;
    // Overheads: without a center by choice (ADR-0007).
    overhead_revenue: string;
    overhead_cost: string;
    previous_revenue: string | null;
    previous_cost: string | null;
    previous_margin: string | null;
  };
  centers: {
    id: number;
    name: string;
    revenue: string;
    cost: string;
    margin: string;
    other_revenue: string;
    other_cost: string;
    previous_margin: string | null;
  }[];
  operators: { name: string; revenue: string; cost_share: string; margin: string; previous_margin: string | null }[];
  sectors: { name: string; revenue: string; cost_share: string; margin: string; previous_margin: string | null }[];
  months: { month: string; revenue: string; cost: string; fixed_cost: string; margin: string; previous_margin: string | null; partial: boolean }[];
};

export type Sector = { id: number; name: string; keywords: string; operators: number };

export type OperatorSector = {
  counterparty_id: number;
  name: string;
  sector_id: number | null;
  lines: number;
  lines_without_sector: number;
  revenue: string;
};

// A category given to expenses on FIC and the center the system derives from it
// (ADR-0007).
export type CategoryChoiceKind = "auto" | "center" | "none";

export type FicCategory = {
  category: string;
  documents: number;
  amount: string;
  decided: number;
  suppliers: { name: string; centers: number }[];
  choice: CategoryChoiceKind;
  shopping_center_id: number | null;
  suggested: string | null;
  ambiguous: string[];
};

export type PositionKind = "fisso" | "temporaneo" | "natale";

export const POSITION_LABELS: Record<PositionKind, string> = {
  fisso: "Fisso",
  temporaneo: "Spazio temporaneo",
  natale: "Mercatino di Natale",
};

export type Position = {
  operator: string;
  counterparty_id: number | null;
  center: string;
  center_id: number;
  brand: string | null;
  sector: string | null;
  kind: PositionKind;
  start: string | null;
  end: string | null;
  days: number;
  ongoing: boolean;
  amount: string;
  // Type chosen by hand (ADR-0025), not derived from the invoices.
  chosen: boolean;
};

export type ReviewLine = {
  line_id: number;
  document_id: number;
  number: string | null;
  document_date: string;
  counterparty: string | null;
  description: string;
  amount: string;
  centers: string[];
  problems: string[];
};

export type UnassignedDocument = {
  id: number;
  direction: "issued" | "received";
  number: string | null;
  document_date: string;
  counterparty_id: number | null;
  counterparty: string | null;
  amount_net: string;
  lines: string[];
};

export type BankMovement = {
  id: number;
  booking_date: string;
  amount: string;
  description: string;
  proforma_id: number | null;
  // Matched to a proforma, an invoice or an expense (ADR-0009).
  matched: boolean;
  match_label: string | null;
  match_method: string | null;
  // The one-off cost was born from the movement: unlinking makes it disappear
  // (ADR-0022).
  creates_cost: boolean;
};

// A fixed cost installment an outgoing movement can pay (ADR-0022).
export type CostItem = {
  key: string;
  description: string;
  category: string;
  kind: "ricorrente" | "occasionale";
  date: string;
  amount: string;
  left: string;
};

// An item to collect or to pay (ADR-0009).
export type OpenItem = {
  key: string;
  kind: "fattura" | "spesa" | "proforma";
  counterparty: string;
  number: string | null;
  date: string;
  due_date: string | null;
  total: string;
  paid: string;
  left: string;
  centers: string[];
  overdue_days: number;
};

export type OpenItems = { since: string; has_movements: boolean; items: OpenItem[] };

// Year-end projections and Christmas markets (ADR-0021).
export type ProjectionAmounts = { revenue: string; cost: string; margin: string; count: number };

export type ChristmasCenter = {
  id: number;
  name: string;
  signed: number;
  pending: number;
  revenue: string;
  cost: string;
  margin: string;
  extra: string;
  invoiced_margin: string;
  previous_margin: string | null;
  // The center's forecast margin: from the contracts if there are any,
  // otherwise what was already invoiced in the season ("source" says which).
  forecast_margin: string;
  source: "contratti" | "fatture";
};

export type Projections = {
  year: number;
  today: string;
  actual: { revenue: string; cost: string; margin: string; advance_margin: string };
  contracts: ProjectionAmounts;
  pending: ProjectionAmounts;
  estimate: ProjectionAmounts;
  // Forecast sales - forecast purchases = forecast margin.
  forecast_revenue: string;
  forecast_cost: string;
  forecast_margin: string;
  // The fixed costs falling in the year and in the year before (Fixed costs
  // section, ADR-0022).
  fixed_costs: string;
  previous_fixed_costs: string;
  net_profit: string;
  previous_margin: string;
  previous_net_profit: string;
  // The year and the two before it, if never imported from FIC.
  missing_years: number[];
  months: { month: number; margin: string; previous_margin: string; before_previous_margin: string; future: boolean }[];
  centers: {
    id: number;
    name: string;
    actual_margin: string;
    contracts_margin: string;
    estimate_margin: string;
    forecast_revenue: string;
    forecast_margin: string;
    previous_margin: string | null;
  }[];
  christmas: {
    season: string;
    start: string;
    end: string;
    centers: ChristmasCenter[];
    margin: string;
    forecast_margin: string;
    extra: string;
    invoiced_margin: string;
    previous_margin: string;
    signed: number;
    pending: number;
  };
};

// The company's fixed costs (ADR-0022).
export type CostKind = "ricorrente" | "occasionale";
export type CostFrequency = "mensile" | "bimestrale" | "trimestrale" | "semestrale" | "annuale";

export type CostCategory = { id: number; name: string; costs: number };

export type FixedCost = {
  id: number;
  description: string;
  category_id: number;
  category: string;
  amount: string;
  kind: CostKind;
  frequency: CostFrequency | null;
  start_date: string;
  end_date: string | null;
  notes: string | null;
  // How much it makes in the requested year and when it falls next.
  year_total: string;
  next_date: string | null;
  // Where it comes from (ADR-0022): a payslip, an F24 or typed by hand (null).
  source: "busta_paga" | "f24" | null;
};

// A payslip or an F24 read from the PDF, before importing it (ADR-0022).
export type CostImportItem = {
  index: number;
  kind: "busta_paga" | "f24";
  person: string | null;
  month: string;
  month_label: string;
  cost_date: string;
  due_date: string | null;
  amount: string;
  description: string;
  details: { label: string; amount: string }[];
  imported: boolean;
  warning: string | null;
};

export type FixedCosts = {
  year: number;
  total: string;
  previous_total: string;
  months: string[];
  categories: { id: number; name: string; total: string }[];
  costs: FixedCost[];
};

// Reminders and calendar (ADR-0026).
export type Person = { id: number; name: string };

export type Reminder = {
  id: number;
  title: string;
  notes: string | null;
  due_date: string | null;
  // "09:30:00"
  due_time: string | null;
  important: boolean;
  done: boolean;
  done_at: string | null;
  done_by: string | null;
  created_by: string | null;
  created_by_id: number | null;
  assigned_to: Person | null;
  can_delete: boolean;
};

export type CalendarKind = "promemoria" | "spot" | "contratto" | "proforma" | "costo";

export type CalendarEvent = {
  date: string;
  time: string | null;
  kind: CalendarKind;
  title: string;
  detail: string;
  url: string;
  important: boolean;
  done: boolean;
  reminder_id: number | null;
};

// Payment reminders (ADR-0011).
export type OverdueItem = {
  key: string;
  kind: "fattura" | "spesa" | "proforma";
  counterparty: string;
  number: string | null;
  date: string;
  due_date: string | null;
  overdue_days: number;
  total: string;
  left: string;
  centers: string[];
  email: string | null;
  sent_count: number;
  last_sent: string | null;
  // When the next reminder will go out on its own (ADR-0011); null if the email
  // is missing, if two have already gone out or if automatic sending is off.
  auto_next: string | null;
};

export type DunningAuto = { auto_enabled: boolean; first_after_days: number; repeat_after_days: number };

export type DunningOverview = {
  configured: boolean;
  sender: string;
  auto: DunningAuto;
  // Why automatic sending is on but stopped (old bank statement...).
  auto_paused: string | null;
  bank_up_to: string | null;
  items: OverdueItem[];
};

export type DunningTemplate = { id: number; name: string; subject: string; body: string };

export type DunningSent = {
  id: number;
  item_key: string;
  document_label: string;
  to_email: string;
  subject: string;
  body: string;
  sent_at: string;
  sent_by: string | null;
  automatic: boolean;
};
