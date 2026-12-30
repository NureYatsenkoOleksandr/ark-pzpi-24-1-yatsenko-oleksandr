#include <gtest/gtest.h>

#include "price.h"

TEST(GetPriceTest, AddsPricePerKilogram) {
  EXPECT_DOUBLE_EQ(getPrice(2.0), 90.0);
}

TEST(GetPriceTest, RejectsZeroWeight) {
  EXPECT_THROW(getPrice(0.0),
               std::invalid_argument);
}
