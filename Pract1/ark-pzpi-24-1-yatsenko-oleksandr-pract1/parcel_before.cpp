#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

namespace fs = std::filesystem;

struct P {
  int s;
  double w;
};

struct Parcel {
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

// Рекомендація 1: незрозумілі імена
double calc(std::vector<P> d) {
  double r = 0;
  for (size_t i = 0; i < d.size(); i++) {
    if (d[i].s == 2) r += d[i].w;
  }
  return r;
}

// Рекомендація 2: ручне керування пам'яттю
void printLabel(int parcelId) {
  Label* label = new Label(parcelId);

  if (!label->isValid()) {
    return;  // витік пам'яті
  }

  label->print();
  delete label;
}

// Рекомендація 3: вкладені умови
bool canHandOver(const Parcel& parcel) {
  if (parcel.isSealed) {
    if (parcel.hasOperator) {
      if (!parcel.hasOpenClaim) {
        return true;
      } else {
        return false;
      }
    } else {
      return false;
    }
  }
  return false;
}

// Рекомендація 4: помилку приховано
std::string readRoute(const fs::path& path) {
  std::ifstream file(path);
  if (!file) {
    return "";
  }

  std::string route;
  std::getline(file, route);
  return route;
}
