#include <filesystem>
#include <fstream>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

namespace fs = std::filesystem;

enum class Status { Created, Delivered };

struct Parcel {
  Status status;
  double weightKg;
  bool isSealed;
  bool hasOperator;
  bool hasOpenClaim;
};

class Label {
public:
  explicit Label(int parcelId) : parcelId_(parcelId) {}
  bool isValid() const { return parcelId_ > 0; }
  void print() const {}

private:
  int parcelId_;
};

// Рекомендація 1: змістовні імена, передавання за посиланням
double sumDeliveredWeight(
    const std::vector<Parcel>& parcels) {
  double totalWeightKg = 0.0;

  for (const auto& parcel : parcels) {
    if (parcel.status == Status::Delivered) {
      totalWeightKg += parcel.weightKg;
    }
  }

  return totalWeightKg;
}

// Рекомендація 2: RAII та std::unique_ptr
void printLabel(int parcelId) {
  const auto label =
      std::make_unique<Label>(parcelId);

  if (!label->isValid()) {
    return;  // пам'ять звільнено
  }

  label->print();
}

// Рекомендація 3: ранній вихід
bool canHandOver(const Parcel& parcel) {
  if (!parcel.isSealed) return false;
  if (!parcel.hasOperator) return false;

  return !parcel.hasOpenClaim;
}

// Рекомендація 4: виняток із причиною збою
std::string readRoute(const fs::path& path) {
  std::ifstream file(path);
  if (!file) {
    throw std::runtime_error(
        "Cannot open " + path.string());
  }

  std::string route;
  if (!std::getline(file, route)) {
    throw std::runtime_error(
        "No route in " + path.string());
  }
  return route;
}
