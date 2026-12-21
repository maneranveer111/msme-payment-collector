import type { components } from "./schema";

export type Schema = components["schemas"];

export type UserRegisterRequest = Schema["RegisterRequest"];
export type UserLoginRequest = Schema["LoginRequest"];
export type TokenResponse = Schema["TokenResponse"];
export type MeResponse = Schema["MeResponse"];
export type MembershipSummary = Schema["MembershipSummary"];

export type BusinessCreate = Schema["BusinessCreate"];
export type BusinessUpdate = Schema["BusinessUpdate"];
export type BusinessResponse = Schema["BusinessResponse"];

export type MemberCreate = Schema["MemberAddRequest"];
export type MemberResponse = Schema["MemberResponse"];

export type BuyerCreate = Schema["BuyerCreate"];
export type BuyerUpdate = Schema["BuyerUpdate"];
export type BuyerResponse = Schema["BuyerResponse"];
export type BuyerListResponse = Schema["BuyerListResponse"];

export type DashboardResponse = Schema["DashboardResponse"];

export type NotificationResponse = Schema["NotificationResponse"];
export type NotificationListResponse = Schema["NotificationListResponse"];

export type Role = "owner" | "staff" | "accountant";
