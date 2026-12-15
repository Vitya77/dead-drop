export type Account = {
  id: string;
  email: string;
  displayName: string;
  status: "ACTIVE" | "UNVERIFIED" | "SUSPENDED";
  isAdmin: boolean;
  lastCheckInAt: string | null;
};
export type Condition = "DATE" | "APPROVAL" | "INACTIVITY";
export type Policy = {
  operator: "ALL" | "ANY" | null;
  conditions: Condition[];
  releaseAt: string | null;
  inactivityDays: number | null;
};
export type CapsuleState = "DRAFT" | "ACTIVE" | "PAUSED" | "RELEASED";
export type CapsuleSummary = {
  id: string;
  title: string;
  state: CapsuleState;
  updatedAt: string;
};
export type CapsuleWrite = {
  title: string;
  message: string;
  recipients: string[];
  approvers: string[];
  policy: Policy;
};
export type Capsule = CapsuleSummary &
  CapsuleWrite & {
    version: number;
    activationId: string | null;
    activatedAt: string | null;
    releasedAt: string | null;
    conditionStatus: Partial<Record<Condition, boolean>>;
    inactivity: null | {
      baselineAt: string;
      expiresAt: string;
      warningStartedAt: string | null;
      graceEndsAt: string | null;
    };
  };
export type Resource<T> = { data: T; etag: string | null };
export type Page<T> = { items: T[]; nextCursor?: string | null };
export type Received = {
  capsuleId: string;
  ownerDisplayName: string;
  status: "LOCKED" | "AVAILABLE" | "ACCESS_REMOVED";
  invitedAt: string;
  releasedAt: string | null;
};
export type ReleasedContent = {
  capsuleId: string;
  ownerDisplayName: string;
  title: string;
  message: string;
  releasedAt: string;
};
export type ApprovalRequest = {
  approvalId: string;
  capsuleId: string;
  ownerDisplayName: string;
  activationId: string;
  approved: boolean;
  policy: Policy;
  approverCount: number;
};
export type Notice = {
  id: string;
  kind:
    | "INVITATION"
    | "APPROVAL_REQUEST"
    | "INACTIVITY_WARNING"
    | "CAPSULE_RELEASED"
    | "ACCOUNT_NOTICE";
  capsuleId: string | null;
  createdAt: string;
  read: boolean;
};
export type History = {
  events: { type: string; at: string; outcome: string }[];
  emails: {
    kind: string;
    recipient: string;
    status: string;
    retryCycle: number;
  }[];
};
export type AdminAccount = Omit<Account, "lastCheckInAt"> & { createdAt: string };
export type FailedEmail = {
  id: string;
  kind: string;
  recipientEmail: string;
  retryCycle: number;
  attempts: number;
  failedAt: string;
  errorCode: string | null;
};
export type FieldError = { field: string; code: string; message: string };
export type Problem = {
  title: string;
  status: number;
  code: string;
  detail?: string;
  traceId?: string;
  errors?: FieldError[];
};
