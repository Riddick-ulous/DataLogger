/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file           : main.c
  * @brief          : Main program body
  ******************************************************************************
  * @attention
  *
  * Copyright (c) 2024 STMicroelectronics.
  * All rights reserved.
  *
  * This software is licensed under terms that can be found in the LICENSE file
  * in the root directory of this software component.
  * If no LICENSE file comes with this software, it is provided AS-IS.
  *
  ******************************************************************************
  */
/* USER CODE END Header */
/* Includes ------------------------------------------------------------------*/
#include "main.h"
#include "adc.h"
#include "dma.h"
#include "fdcan.h"
#include "usart.h"
#include "spi.h"
#include "gpio.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */

/* USER CODE END Includes */

/* Private typedef -----------------------------------------------------------*/
/* USER CODE BEGIN PTD */

/* USER CODE END PTD */

/* Private define ------------------------------------------------------------*/
/* USER CODE BEGIN PD */
const uint8_t NumberOfChannels_10ms = 1;

const uint8_t NumberAllChannels = NumberOfChannels_10ms;
/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN PM */

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/

/* USER CODE BEGIN PV */

extern volatile unsigned long systime;
unsigned long time_old_10ms = 0;
uint8_t sys_10ms_cycle_cplt = 0;
unsigned long time_old_100ms = 0;
uint8_t sys_100ms_cycle_cplt = 0;
unsigned long time_old_200ms = 0;
uint8_t sys_200ms_cycle_cplt = 0;
uint8_t executiontime_100ms = 0;
uint8_t executiontime_10ms = 0;


//char Channels100ms[] = {'Test'};
//uint16_t DLCFactorTable_100ms[0] = {4}; //defines the DLC multiplyer according to the Channel ID e.g. a uint32 is 4 bytes and gets a 4, a uint16 is 2 bytes and gets a 2
//uint8_t loggedData100ms[sizeof(Channels100ms)][1000]; // Channel ID & Data Point
//uint16_t timestep_100ms = 0; // Number of intervalls in the current logging period
//uint16_t DLCLength[sizeof(Channels100ms)+sizeof(Channels100ms)]; // Array that stores the DLC for each logges data Array




// Parameters for one speed of loop of datalogging

//Log channel List
//Channels[loopID][ChannelID]
//1 = 10ms 0=Systime, 1=executiontime10ms
//2 = 100ms 2=executiontime100ms

uint16_t i = 0;

uint8_t Channels[] = {0, 1, 2}; // write channel ID's into here
uint16_t ChannelRates[] = {100, 100, 10}; // in Hz
uint8_t DLCFactorTable[] = {4, 1, 1}; //defines the DLC multiplyer according to the Channel ID e.g. a uint32 is 4 bytes and gets a 4, a uint16 is 2 bytes and gets a 2

uint16_t ChannelOffset[sizeof(Channels)+1];
uint16_t FullLogDataSize = 0;

uint8_t loggedData[2][1000]; // backup register array and size based on max size of data thats transferable
uint8_t UseBackupArray = 0;
uint16_t LogDataArrayPosition = 0;

uint8_t SendLogData = 0;
uint8_t EnableDataLogging = 0;
uint8_t EnableDataLoggingCommandRecieved = 0;
uint8_t UseBackupArrayTemp = 0;
uint8_t SetDataNotReadyLineTimer = 0;


//uint16_t DLCLength_10ms[sizeof(Channels10ms)]; // Array that stores the DLC for each logs data Array

uint16_t timestep_10ms = 0; // Number of intervalls in the current logging period
uint16_t timestep_100ms = 0; // Number of intervalls in the current logging period

//Global Datalogging Parameters
//uint16_t LogDataDLCLengthTable[sizeof(Channels10ms) + sizeof(Channels100ms)];
//uint8_t TotalChannelCount = sizeof(Channels10ms) + sizeof(Channels100ms);



//uint16_t TransmissionSize = 0;

volatile uint8_t PI_RX_Buffer[1];
//volatile uint8_t PI_TX_Buffer[100];
uint32_t testvalue = 0;

volatile uint16_t adc_dma_result[2];
uint8_t adc_conv_complete_flag = 0;
uint8_t InPinState = 0;
volatile uint8_t InPinState_Interrupt = 0;
uint8_t Data_ready = 0;

uint8_t MasterCommand = 0;
//uint8_t DLCSendRequest = 0;
//uint8_t DLCTransmissionActive = 0;
//uint8_t DataSendRequest = 0;
//uint8_t LogDataTransmissionActive = 0;

volatile uint8_t LED_TX_Buffer[12]; // DATA to send
uint8_t R = 0;
uint8_t G = 0;
uint8_t B = 0;


/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
void SystemClock_Config(void);
/* USER CODE BEGIN PFP */

/* USER CODE END PFP */

/* Private user code ---------------------------------------------------------*/
/* USER CODE BEGIN 0 */

/* USER CODE END 0 */

/**
  * @brief  The application entry point.
  * @retval int
  */
int main(void)
{
  /* USER CODE BEGIN 1 */

  /* USER CODE END 1 */

  /* MCU Configuration--------------------------------------------------------*/

  /* Reset of all peripherals, Initializes the Flash interface and the Systick. */
  HAL_Init();

  /* USER CODE BEGIN Init */

  /* USER CODE END Init */

  /* Configure the system clock */
  SystemClock_Config();

  /* USER CODE BEGIN SysInit */

  /* USER CODE END SysInit */

  /* Initialize all configured peripherals */
  MX_GPIO_Init();
  MX_DMA_Init();
  MX_LPUART1_UART_Init();
  MX_SPI2_Init();
  MX_SPI3_Init();
  MX_ADC1_Init();
  MX_FDCAN2_Init();
  /* USER CODE BEGIN 2 */
  //SPI2->DR = 0x01; // write hex 1 into SPI register to indicate data transfer is not ready

  HAL_ADCEx_Calibration_Start(&hadc1, ADC_SINGLE_ENDED);
  //HAL_ADC_Start_DMA(&hadc1,(uint32_t*)&adc_dma_result,2);


  /* USER CODE END 2 */

  /* Infinite loop */
  /* USER CODE BEGIN WHILE */

  HAL_GPIO_WritePin(DataNotReadyLine_GPIO_Port,DataNotReadyLine_Pin, GPIO_PIN_SET); // set that logdata is not ready to be read

  ChannelOffset[0] = 0;
  for (i = 0; i < sizeof(Channels); i++){
  	ChannelOffset[i+1] = DLCFactorTable[i] * (ChannelRates[i] / LogDataPollRate);

  }
  for (i = 0; i < sizeof(Channels); i++){
	  ChannelOffset[i+1] = ChannelOffset[i] + ChannelOffset[i+1];
  }
  FullLogDataSize = ChannelOffset[i];



  LED_TX_Buffer[0] = 0;
  LED_TX_Buffer[1] = 0;
  LED_TX_Buffer[2] = 0;
  LED_TX_Buffer[3] = 0;

  LED_TX_Buffer[4] = 0b11111111;
  LED_TX_Buffer[5] = 255;
  LED_TX_Buffer[6] = 0;
  LED_TX_Buffer[7] = 255;

  LED_TX_Buffer[8] = 255;
  LED_TX_Buffer[9] = 255;
  LED_TX_Buffer[10] = 255;
  LED_TX_Buffer[11] = 255;



  while (1)
  {

	  if((systime - time_old_10ms) >= 10){ //10ms | 100Hz

		  if(systime == SetDataNotReadyLineTimer){
			  HAL_GPIO_WritePin(DataNotReadyLine_GPIO_Port,DataNotReadyLine_Pin, GPIO_PIN_SET);
		  }

		  time_old_10ms = systime;
		  HAL_ADC_Start_DMA(&hadc1,(uint32_t*)&adc_dma_result,2);
		  adc_conv_complete_flag = 0;
		  R ++;
		  G = G +2;
		  B = B +3;

		  LED_TX_Buffer[5] = R;
		  LED_TX_Buffer[6] = G;
		  LED_TX_Buffer[7] = B;

		  HAL_SPI_Transmit(&hspi3, (uint8_t*) &LED_TX_Buffer, 12, 10);

		  //HAL_GPIO_TogglePin(GPIO_Out_1_GPIO_Port,GPIO_Out_1_Pin);
		  //HAL_GPIO_TogglePin(GPIO_Out_2_GPIO_Port,GPIO_Out_2_Pin);
		  InPinState = HAL_GPIO_ReadPin(GPIO_In_1_GPIO_Port,GPIO_In_1_Pin);

		  if (R>=100){
			  R=0;
		  }

		  if (G>=150){
			  R=0;
		  }

		  if (B>=200){
			  R=0;
		  }


		  //save log values
		  //TimeStep, Lokaler Offset, Globaler Offset
		  if(EnableDataLogging){
			  //Channel0
			  loggedData[UseBackupArray][LogDataArrayPosition] = (uint32_t) systime >> 24;
			  LogDataArrayPosition ++;
			  loggedData[UseBackupArray][LogDataArrayPosition] = ((uint32_t) systime >> 16) & 0xff;
			  LogDataArrayPosition ++;
			  loggedData[UseBackupArray][LogDataArrayPosition] = ((uint32_t) systime >> 8) & 0xff;
			  LogDataArrayPosition ++;
			  loggedData[UseBackupArray][LogDataArrayPosition] = (uint32_t) systime & 0xff;
			  LogDataArrayPosition ++;
			  // loggedData[UseBackupArray][timestep_10ms + 1 + ChannelOffset[LogSystimeChannelID]] = ((uint32_t) systime >> 16) & 0xff; Blockwise transmission logic
			  // Channel1
			  executiontime_10ms = time_old_10ms - systime;
			  loggedData[UseBackupArray][LogDataArrayPosition] = executiontime_10ms;
			  LogDataArrayPosition ++;

			  timestep_10ms++;

		  }
		  sys_10ms_cycle_cplt = 1;
	  }

	  if((systime - time_old_100ms) >= 100 && sys_10ms_cycle_cplt == 1){ // 100ms | 10Hz
	 		  time_old_100ms = systime;


	 		 if(EnableDataLogging){
	 			 // Channel2
	 			 executiontime_100ms = time_old_100ms - systime;
	 			 loggedData[UseBackupArray][LogDataArrayPosition] = executiontime_100ms;
	 			 LogDataArrayPosition ++;
	 			 timestep_100ms++;
	 		 }
	 		sys_100ms_cycle_cplt = 1;
	  }
	  if((systime - time_old_200ms) >= 200  && sys_100ms_cycle_cplt == 1){ // 200ms | 5Hz
		  time_old_200ms = systime;

		  if(EnableDataLogging){
			  SendLogData = 1; // set send log data to start log data transmission.
			  SendLogData = TRUE;
			  HAL_GPIO_WritePin(DataNotReadyLine_GPIO_Port,DataNotReadyLine_Pin, GPIO_PIN_SET);
		  }

		  if(SendLogData){

			  // possibility here to set error flag when data not ready line is still low that we have data overrun
		  			  UseBackupArrayTemp = UseBackupArray;
		  			  if(UseBackupArray){
		  				  UseBackupArray = FALSE;
		  			  }else{
		  				  UseBackupArray = TRUE;
		  			  }
		  			  LogDataArrayPosition = 0;
		  			  timestep_10ms = 0;
		  			  timestep_100ms = 0;
		  			  HAL_SPI_Transmit_IT(&hspi2, loggedData[UseBackupArrayTemp], FullLogDataSize);
		  			  UseBackupArrayTemp = 0;
		  			  HAL_GPIO_WritePin(DataNotReadyLine_GPIO_Port,DataNotReadyLine_Pin, GPIO_PIN_RESET);
		  			  SetDataNotReadyLineTimer = systime + 100;
		  			  SendLogData = 0;
		  			  HAL_GPIO_TogglePin(GPIO_Out_1_GPIO_Port,GPIO_Out_1_Pin);
		  		  }

		  if(EnableDataLoggingCommandRecieved == TRUE & EnableDataLogging == FALSE){ // when we recieved the enable data logging we want to start logging thze data beginning at first "new" programm cycle to make sure the data is properly ordered,  eaning after ending the slowest loop in the programm
			  EnableDataLogging = 1;
		  }else if(EnableDataLoggingCommandRecieved == FALSE & EnableDataLogging == TRUE){ // when we turn off data logging we want to clear the timestep counters to make sure we write a complete new array when logging is reinitialized
			  EnableDataLogging = 0;
			  timestep_10ms = 0;
			  timestep_100ms = 0;
		  }

		  sys_200ms_cycle_cplt = 0;



		  // evtl. die funktionen lieber in den schnellsten loop das die anfrage zeitig umgesetzt wird oder sogar außerhalb der loops?
		  // Function CalcTransmitDLC
		  /*
		  if(DLCSendRequest){
			  //PI_TX_Buffer[0] = 0x02; // indicate that second byte is DLC code
			  // in the future iterate with for loop through the channel ID'S and the corresponding dlctable entry and timestep value
			  for (i = 0;sizeof(Channels10ms) ;i++){
				  DLCLength_10ms[i] = timestep_10ms * DLCFactorTable_10ms[i];
			  }
			  for (i = 0;sizeof(Channels100ms) ;i++){
				  DLCLength_100ms[i] = timestep_100ms * DLCFactorTable_100ms[i];
			  }
			  for (i = 0;TotalChannelCount ;i++){
			  LogDataDLCLengthTable[i] = DLCLength_10ms[i]



			  PI_TX_Buffer[1] = DLCLength_10ms;
			  // no buffer needed can write directly LogDataDLCTable

			  HAL_SPI_Transmit_IT(&hspi2, PI_TX_Buffer, 2); //Determine Buffer size according to number of channels
			  DLCSendRequest = FALSE;
			  DLCTransmissionActive = TRUE;
			  HAL_GPIO_WritePin(DataNotReadyLine_GPIO_Port,DataNotReadyLine_Pin, GPIO_PIN_RESET);
		  }
		  */

		  // Function TransmitLogData


		  /*
		  if(DataSendRequest){
			  for(i = 0; i <= sizeof(DLCLength); i++){
				  TransmissionSize = TransmissionSize + DLCLength[i];
			  }
			  HAL_SPI_Transmit_IT(&hspi2, loggedData10ms, TransmissionSize);
			  TransmissionSize = 0;

			  DLCTransmissionActive = FALSE;
			  DataSendRequest = FALSE;
			  LogDataTransmissionActive = TRUE;
			  HAL_GPIO_WritePin(DataNotReadyLine_GPIO_Port,DataNotReadyLine_Pin, GPIO_PIN_RESET);
		  }

		  */

	  }

	  /* USER CODE END WHILE */

	  /*
	  if(timestep_10ms >= (100 / LogDataPollRate) && timestep_100ms >= (10 / LogDataPollRate)){
		  SendLogData = TRUE;
		  HAL_GPIO_WritePin(DataNotReadyLine_GPIO_Port,DataNotReadyLine_Pin, GPIO_PIN_SET);
	  }
	   */
	  sys_10ms_cycle_cplt = 0;
	  sys_100ms_cycle_cplt = 0;
	  sys_200ms_cycle_cplt = 0;
	  /* USER CODE BEGIN 3 */
  }
  /* USER CODE END 3 */
}

/**
  * @brief System Clock Configuration
  * @retval None
  */
void SystemClock_Config(void)
{
  RCC_OscInitTypeDef RCC_OscInitStruct = {0};
  RCC_ClkInitTypeDef RCC_ClkInitStruct = {0};

  /** Configure the main internal regulator output voltage
  */
  HAL_PWREx_ControlVoltageScaling(PWR_REGULATOR_VOLTAGE_SCALE1_BOOST);

  /** Initializes the RCC Oscillators according to the specified parameters
  * in the RCC_OscInitTypeDef structure.
  */
  RCC_OscInitStruct.OscillatorType = RCC_OSCILLATORTYPE_HSI;
  RCC_OscInitStruct.HSIState = RCC_HSI_ON;
  RCC_OscInitStruct.HSICalibrationValue = RCC_HSICALIBRATION_DEFAULT;
  RCC_OscInitStruct.PLL.PLLState = RCC_PLL_ON;
  RCC_OscInitStruct.PLL.PLLSource = RCC_PLLSOURCE_HSI;
  RCC_OscInitStruct.PLL.PLLM = RCC_PLLM_DIV4;
  RCC_OscInitStruct.PLL.PLLN = 85;
  RCC_OscInitStruct.PLL.PLLP = RCC_PLLP_DIV2;
  RCC_OscInitStruct.PLL.PLLQ = RCC_PLLQ_DIV2;
  RCC_OscInitStruct.PLL.PLLR = RCC_PLLR_DIV2;
  if (HAL_RCC_OscConfig(&RCC_OscInitStruct) != HAL_OK)
  {
    Error_Handler();
  }

  /** Initializes the CPU, AHB and APB buses clocks
  */
  RCC_ClkInitStruct.ClockType = RCC_CLOCKTYPE_HCLK|RCC_CLOCKTYPE_SYSCLK
                              |RCC_CLOCKTYPE_PCLK1|RCC_CLOCKTYPE_PCLK2;
  RCC_ClkInitStruct.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
  RCC_ClkInitStruct.AHBCLKDivider = RCC_SYSCLK_DIV1;
  RCC_ClkInitStruct.APB1CLKDivider = RCC_HCLK_DIV1;
  RCC_ClkInitStruct.APB2CLKDivider = RCC_HCLK_DIV1;

  if (HAL_RCC_ClockConfig(&RCC_ClkInitStruct, FLASH_LATENCY_4) != HAL_OK)
  {
    Error_Handler();
  }
}

/* USER CODE BEGIN 4 */

void HAL_GPIO_EXTI_Callback(uint16_t GPIO_Pin){

	if ( GPIO_Pin == SPI2_NSS_Pin) { // if NSS DFE Pin is low
		HAL_SPI_Receive_IT(&hspi2, PI_RX_Buffer, sizeof(PI_RX_Buffer));
		MasterCommand = PI_RX_Buffer[0];
		//HAL_GPIO_TogglePin(GPIO_Out_2_GPIO_Port,GPIO_Out_2_Pin);
	    }

	  if(GPIO_Pin == GPIO_PIN_6 && InPinState_Interrupt == 0) {
		  InPinState_Interrupt = 1;
	  } else {
		  InPinState_Interrupt = 0;
	  }
}

void HAL_SPI_RxCpltCallback(SPI_HandleTypeDef *hspi){

	HAL_GPIO_TogglePin(GPIO_Out_2_GPIO_Port,GPIO_Out_2_Pin);

	MasterCommand = PI_RX_Buffer[0];

	if(MasterCommand == MstrCmnd_EnableDataLogging){ // 0x02
		HAL_GPIO_WritePin(DataNotReadyLine_GPIO_Port,DataNotReadyLine_Pin, GPIO_PIN_SET);
		EnableDataLoggingCommandRecieved = TRUE;
	}
	if(MasterCommand == MstrCmnd_SendData){ // 0x01
		HAL_GPIO_WritePin(DataNotReadyLine_GPIO_Port,DataNotReadyLine_Pin, GPIO_PIN_SET); // when log data read is finished set pin back to high
	}
	if(MasterCommand == MstrCmnd_DisableDataLogging){ // 0x03
		HAL_GPIO_WritePin(DataNotReadyLine_GPIO_Port,DataNotReadyLine_Pin, GPIO_PIN_SET);
		EnableDataLoggingCommandRecieved = FALSE;
	}


	/*

	if(MasterCommand == MstrCmnd_SendDLC && DLCSendRequest == FALSE && DLCTransmissionActive == FALSE && DataSendRequest == FALSE && LogDataTransmissionActive == FALSE){
		DLCSendRequest = TRUE;
		HAL_GPIO_WritePin(DataNotReadyLine_GPIO_Port,DataNotReadyLine_Pin, GPIO_PIN_SET);
	}
	if(MasterCommand == MstrCmnd_SendDLC && DLCSendRequest == FALSE && DLCTransmissionActive == TRUE && LogDataTransmissionActive == FALSE){
		DLCTransmissionActive = FALSE;
		HAL_GPIO_WritePin(DataNotReadyLine_GPIO_Port,DataNotReadyLine_Pin, GPIO_PIN_SET);
	}
	if(MasterCommand == MstrCmnd_SendData && DLCSendRequest == FALSE && DLCTransmissionActive == FALSE && DataSendRequest == FALSE &&  LogDataTransmissionActive == FALSE){
		DataSendRequest = TRUE;
		HAL_GPIO_WritePin(DataNotReadyLine_GPIO_Port,DataNotReadyLine_Pin, GPIO_PIN_SET);
	}
	if(MasterCommand == MstrCmnd_SendData && DLCSendRequest == FALSE && DLCTransmissionActive == FALSE && DataSendRequest == FALSE && LogDataTransmissionActive == TRUE){
		LogDataTransmissionActive = FALSE;
		HAL_GPIO_WritePin(DataNotReadyLine_GPIO_Port,DataNotReadyLine_Pin, GPIO_PIN_SET);
	}
	*/





}

void HAL_ADC_ConvCpltCallback(ADC_HandleTypeDef* hadc){
	// I set adc_conv_complete_flag variable to 1 when,
	// HAL_ADC_ConvCpltCallback function is call.
	adc_conv_complete_flag = 1;
}

void HAL_SPI_ErrorCallback(SPI_HandleTypeDef *hspi){

	HAL_GPIO_TogglePin(GPIO_Out_1_GPIO_Port,GPIO_Out_1_Pin);

}
/* USER CODE END 4 */

/**
  * @brief  This function is executed in case of error occurrence.
  * @retval None
  */
void Error_Handler(void)
{
  /* USER CODE BEGIN Error_Handler_Debug */
  /* User can add his own implementation to report the HAL error return state */
  __disable_irq();
  while (1)
  {
  }
  /* USER CODE END Error_Handler_Debug */
}

#ifdef  USE_FULL_ASSERT
/**
  * @brief  Reports the name of the source file and the source line number
  *         where the assert_param error has occurred.
  * @param  file: pointer to the source file name
  * @param  line: assert_param error line source number
  * @retval None
  */
void assert_failed(uint8_t *file, uint32_t line)
{
  /* USER CODE BEGIN 6 */
  /* User can add his own implementation to report the file name and line number,
     ex: printf("Wrong parameters value: file %s on line %d\r\n", file, line) */
  /* USER CODE END 6 */
}
#endif /* USE_FULL_ASSERT */
