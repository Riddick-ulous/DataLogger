/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file           : main.h
  * @brief          : Header for main.c file.
  *                   This file contains the common defines of the application.
  ******************************************************************************
  * @attention
  *
  * Copyright (c) 2025 STMicroelectronics.
  * All rights reserved.
  *
  * This software is licensed under terms that can be found in the LICENSE file
  * in the root directory of this software component.
  * If no LICENSE file comes with this software, it is provided AS-IS.
  *
  ******************************************************************************
  */
/* USER CODE END Header */

/* Define to prevent recursive inclusion -------------------------------------*/
#ifndef __MAIN_H
#define __MAIN_H

#ifdef __cplusplus
extern "C" {
#endif

/* Includes ------------------------------------------------------------------*/
#include "stm32g4xx_hal.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */

/* USER CODE END Includes */

/* Exported types ------------------------------------------------------------*/
/* USER CODE BEGIN ET */

/* USER CODE END ET */

/* Exported constants --------------------------------------------------------*/
/* USER CODE BEGIN EC */

/* USER CODE END EC */

/* Exported macro ------------------------------------------------------------*/
/* USER CODE BEGIN EM */

/* USER CODE END EM */

/* Exported functions prototypes ---------------------------------------------*/
void Error_Handler(void);

/* USER CODE BEGIN EFP */

/* USER CODE END EFP */

/* Private defines -----------------------------------------------------------*/
#define Log_Data_rdy_Pin GPIO_PIN_10
#define Log_Data_rdy_GPIO_Port GPIOF
#define Batt_Meas_Pin GPIO_PIN_1
#define Batt_Meas_GPIO_Port GPIOC
#define VSW_Meas_Pin GPIO_PIN_2
#define VSW_Meas_GPIO_Port GPIOC
#define Heart_AFR_Pin GPIO_PIN_2
#define Heart_AFR_GPIO_Port GPIOF
#define Error_AFR_Pin GPIO_PIN_3
#define Error_AFR_GPIO_Port GPIOA
#define GPIO1_In_Pin GPIO_PIN_4
#define GPIO1_In_GPIO_Port GPIOA
#define GPIO1_5VOut_Pin GPIO_PIN_6
#define GPIO1_5VOut_GPIO_Port GPIOA
#define GPIO1_12VOut_Pin GPIO_PIN_4
#define GPIO1_12VOut_GPIO_Port GPIOC
#define GPIO2_In_Pin GPIO_PIN_5
#define GPIO2_In_GPIO_Port GPIOC
#define GPIO2_5VOut_Pin GPIO_PIN_0
#define GPIO2_5VOut_GPIO_Port GPIOB
#define GPIO2_12VOut_Pin GPIO_PIN_1
#define GPIO2_12VOut_GPIO_Port GPIOB
#define GPIO3_In_Pin GPIO_PIN_2
#define GPIO3_In_GPIO_Port GPIOB
#define GPIO3_5VOut_Pin GPIO_PIN_7
#define GPIO3_5VOut_GPIO_Port GPIOE
#define GPIO3_12VOut_Pin GPIO_PIN_8
#define GPIO3_12VOut_GPIO_Port GPIOE
#define GPIO4_In_Pin GPIO_PIN_9
#define GPIO4_In_GPIO_Port GPIOE
#define GPIO4_5VOut_Pin GPIO_PIN_10
#define GPIO4_5VOut_GPIO_Port GPIOE
#define GPIO4_12VOut_Pin GPIO_PIN_11
#define GPIO4_12VOut_GPIO_Port GPIOE
#define GPIO5_In_Pin GPIO_PIN_12
#define GPIO5_In_GPIO_Port GPIOE
#define GPIO5_5VOut_Pin GPIO_PIN_13
#define GPIO5_5VOut_GPIO_Port GPIOE
#define GPIO5_12VOut_Pin GPIO_PIN_14
#define GPIO5_12VOut_GPIO_Port GPIOE
#define GPIO6_In_Pin GPIO_PIN_15
#define GPIO6_In_GPIO_Port GPIOE
#define GPIO6_5VOut_Pin GPIO_PIN_10
#define GPIO6_5VOut_GPIO_Port GPIOB
#define GPIO6_12VOut_Pin GPIO_PIN_11
#define GPIO6_12VOut_GPIO_Port GPIOB
#define ADC0_CTRL_Pin GPIO_PIN_12
#define ADC0_CTRL_GPIO_Port GPIOB
#define SPI_CS_LOG_Pin GPIO_PIN_13
#define SPI_CS_LOG_GPIO_Port GPIOB
#define ADC0_Pin GPIO_PIN_15
#define ADC0_GPIO_Port GPIOB
#define ADC0_NTC_CTRL_Pin GPIO_PIN_8
#define ADC0_NTC_CTRL_GPIO_Port GPIOD
#define ADC1_Pin GPIO_PIN_9
#define ADC1_GPIO_Port GPIOD
#define ADC1_CTRL_Pin GPIO_PIN_10
#define ADC1_CTRL_GPIO_Port GPIOD
#define ADC1_NTC_CTRL_Pin GPIO_PIN_11
#define ADC1_NTC_CTRL_GPIO_Port GPIOD
#define ADC2_Pin GPIO_PIN_12
#define ADC2_GPIO_Port GPIOD
#define ADC2_CTRL_Pin GPIO_PIN_13
#define ADC2_CTRL_GPIO_Port GPIOD
#define ADC3_Pin GPIO_PIN_14
#define ADC3_GPIO_Port GPIOD
#define ADC2_NTC_CTRL_Pin GPIO_PIN_15
#define ADC2_NTC_CTRL_GPIO_Port GPIOD
#define ADC3_CTRL_Pin GPIO_PIN_6
#define ADC3_CTRL_GPIO_Port GPIOC
#define ADC3_NTC_CTRL_Pin GPIO_PIN_7
#define ADC3_NTC_CTRL_GPIO_Port GPIOC
#define ADC4_CTRL_Pin GPIO_PIN_8
#define ADC4_CTRL_GPIO_Port GPIOC
#define ADC4_NTC_CTRL_Pin GPIO_PIN_9
#define ADC4_NTC_CTRL_GPIO_Port GPIOC
#define ADC4_Pin GPIO_PIN_8
#define ADC4_GPIO_Port GPIOA
#define ADC5_Pin GPIO_PIN_9
#define ADC5_GPIO_Port GPIOA
#define ADC5_CTRL_Pin GPIO_PIN_10
#define ADC5_CTRL_GPIO_Port GPIOA
#define ADC5_NTC_CTRL_Pin GPIO_PIN_12
#define ADC5_NTC_CTRL_GPIO_Port GPIOA
#define CTRL_Data_rdy_Pin GPIO_PIN_15
#define CTRL_Data_rdy_GPIO_Port GPIOA
#define SPI_CS_CTRL_Pin GPIO_PIN_7
#define SPI_CS_CTRL_GPIO_Port GPIOD
#define SPI_CS_RT_Pin GPIO_PIN_6
#define SPI_CS_RT_GPIO_Port GPIOB
#define RT_Data_rdy_Pin GPIO_PIN_7
#define RT_Data_rdy_GPIO_Port GPIOB

/* USER CODE BEGIN Private defines */

/* USER CODE END Private defines */

#ifdef __cplusplus
}
#endif

#endif /* __MAIN_H */
