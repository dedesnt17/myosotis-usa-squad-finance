import { apiRequest } from "./client";
import type { CreateUserRequest, ResetPasswordRequest, UpdateUserRequest, UserResponse, UsersListResponse } from "../../types/api";

export async function listUsers(): Promise<UsersListResponse> {
  return apiRequest<UsersListResponse>("/api/v1/users", { method: "GET" });
}

export async function createUser(payload: CreateUserRequest): Promise<UserResponse> {
  return apiRequest<UserResponse>("/api/v1/users", {
    method: "POST",
    body: payload,
    csrf: true,
  });
}

export async function updateUser(userId: string, payload: UpdateUserRequest): Promise<UserResponse> {
  return apiRequest<UserResponse>(`/api/v1/users/`, {
    method: "PATCH",
    body: payload,
    csrf: true,
  });
}

export async function resetUserPassword(userId: string, payload: ResetPasswordRequest): Promise<UserResponse> {
  return apiRequest<UserResponse>(`/api/v1/users//reset-password`, {
    method: "POST",
    body: payload,
    csrf: true,
  });
}

export async function disableUser(userId: string): Promise<UserResponse> {
  return apiRequest<UserResponse>(`/api/v1/users//disable`, {
    method: "POST",
    csrf: true,
  });
}

export async function enableUser(userId: string): Promise<UserResponse> {
  return apiRequest<UserResponse>(`/api/v1/users//enable`, {
    method: "POST",
    csrf: true,
  });
}
