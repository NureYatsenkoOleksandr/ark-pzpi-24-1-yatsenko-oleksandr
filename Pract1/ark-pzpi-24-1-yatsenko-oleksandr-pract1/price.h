#pragma once

#include <stdexcept>

constexpr double kBasePrice = 50.0;
constexpr double kPricePerKg = 20.0;

/// @brief Returns the delivery price in UAH.
/// @param weightKg Parcel weight, kg.
/// @throws std::invalid_argument if not > 0
inline double getPrice(double weightKg) {
  if (weightKg <= 0.0) {
    throw std::invalid_argument("weight <= 0");
  }
  return kBasePrice + weightKg * kPricePerKg;
}
